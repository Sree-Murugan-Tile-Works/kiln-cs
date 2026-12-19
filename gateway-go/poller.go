package main

import (
	"fmt"
	"log/slog"
	"time"

	"github.com/goburrow/modbus"
)

// Poller reads temperature values from meters on one RS485 bus.
// Each bus gets its own Poller goroutine.
type Poller struct {
	name     string    // "east" or "west" — for logging
	bus      BusConfig
	register RegisterConfig
	polling  PollingConfig
	store    *Store
}

// Run starts the polling loop. Blocks until the done channel is closed.
func (p *Poller) Run(done <-chan struct{}) {
	if p.bus.Port == "" || len(p.bus.Slaves) == 0 {
		slog.Info("poller: skipping bus (not configured)", "bus", p.name)
		return
	}

	slog.Info("poller: starting",
		"bus", p.name,
		"port", p.bus.Port,
		"slaves", len(p.bus.Slaves),
		"stagger_ms", p.bus.StaggerMs,
	)

	// Configure the MODBUS RTU client for this serial port
	handler := modbus.NewRTUClientHandler(p.bus.Port)
	handler.BaudRate = p.bus.Baudrate
	handler.DataBits = p.bus.DataBits
	handler.StopBits = p.bus.StopBits
	handler.Timeout = time.Duration(p.polling.TimeoutMs) * time.Millisecond

	switch p.bus.Parity {
	case "E":
		handler.Parity = "E"
	case "O":
		handler.Parity = "O"
	default:
		handler.Parity = "N"
	}

	if err := handler.Connect(); err != nil {
		slog.Error("poller: failed to open serial port", "bus", p.name, "port", p.bus.Port, "err", err)
		// Retry loop — keep trying to connect
		p.retryConnect(handler, done)
		return
	}
	defer handler.Close()

	client := modbus.NewClient(handler)
	stagger := time.Duration(p.bus.StaggerMs) * time.Millisecond
	interval := time.Duration(p.polling.IntervalS) * time.Second

	// Initial scan immediately
	p.scanAll(handler, client, stagger)

	ticker := time.NewTicker(interval)
	defer ticker.Stop()

	for {
		select {
		case <-done:
			slog.Info("poller: stopping", "bus", p.name)
			return
		case <-ticker.C:
			p.scanAll(handler, client, stagger)
		}
	}
}

// retryConnect keeps trying to open the serial port until success or shutdown.
func (p *Poller) retryConnect(handler *modbus.RTUClientHandler, done <-chan struct{}) {
	for {
		select {
		case <-done:
			return
		case <-time.After(10 * time.Second):
			if err := handler.Connect(); err != nil {
				slog.Warn("poller: retry connect failed", "bus", p.name, "err", err)
				continue
			}
			slog.Info("poller: connected after retry", "bus", p.name)
			client := modbus.NewClient(handler)
			stagger := time.Duration(p.bus.StaggerMs) * time.Millisecond
			interval := time.Duration(p.polling.IntervalS) * time.Second

			p.scanAll(handler, client, stagger)

			ticker := time.NewTicker(interval)
			defer ticker.Stop()
			defer handler.Close()

			for {
				select {
				case <-done:
					slog.Info("poller: stopping", "bus", p.name)
					return
				case <-ticker.C:
					p.scanAll(handler, client, stagger)
				}
			}
		}
	}
}

// scanAll reads all slaves on this bus sequentially with stagger delay.
func (p *Poller) scanAll(handler *modbus.RTUClientHandler, client modbus.Client, stagger time.Duration) {
	start := time.Now()
	okCount := 0
	errCount := 0

	for i, slave := range p.bus.Slaves {
		if i > 0 && stagger > 0 {
			time.Sleep(stagger)
		}

		handler.SlaveId = byte(slave)
		temp, err := p.readMeter(client, slave)
		if err != nil {
			p.store.SetError(slave, err.Error())
			errCount++
			slog.Debug("poller: read failed", "bus", p.name, "slave", slave, "err", err)
		} else {
			p.store.Set(slave, temp)
			okCount++
		}
	}

	elapsed := time.Since(start)
	slog.Info("poller: scan complete",
		"bus", p.name,
		"ok", okCount,
		"errors", errCount,
		"elapsed", elapsed.Round(time.Millisecond),
	)
}

// registerFor resolves the effective register config for a given slave,
// applying any per-slave overrides on top of the global register config.
func (p *Poller) registerFor(slave int) RegisterConfig {
	r := p.register
	ov, ok := p.bus.SlaveOverrides[slave]
	if !ok {
		return r
	}
	if ov.Address != nil {
		r.Address = *ov.Address
	}
	if ov.FunctionCode != nil {
		r.FunctionCode = *ov.FunctionCode
	}
	if ov.DataType != nil {
		r.DataType = *ov.DataType
	}
	if ov.Scale != nil {
		r.Scale = *ov.Scale
	}
	return r
}

// readMeter reads the PV register from one meter with retries.
func (p *Poller) readMeter(client modbus.Client, slave int) (float64, error) {
	var lastErr error
	reg := p.registerFor(slave)

	for attempt := 0; attempt <= p.polling.Retries; attempt++ {
		results, err := client.ReadHoldingRegisters(reg.Address, 1)
		if err != nil {
			lastErr = fmt.Errorf("slave %d: %w", slave, err)
			continue
		}
		if len(results) < 2 {
			lastErr = fmt.Errorf("slave %d: short response (%d bytes)", slave, len(results))
			continue
		}

		// U16 big-endian
		raw := uint16(results[0])<<8 | uint16(results[1])
		temp := float64(raw) * reg.Scale
		return temp, nil
	}

	return 0, lastErr
}
