package main

import (
	"errors"
	"fmt"
	"log/slog"
	"sync"
	"time"

	"github.com/goburrow/serial"
)

// tolerantRTU is a Modbus RTU transport (it implements modbus.Transporter) that survives a noisy RS-485 line.
//
// Why it exists: on the Pi the line behind the ADAM-4561 converters is not biased or terminated, so it sends stray
// 0xFF bytes for up to a second after a good reply, and now and then corrupts a byte. The goburrow library reads a
// fixed number of bytes and never throws stale bytes away, so one stray byte makes every later reply look like it
// came from the wrong slave ("response slave id '31' does not match request '2'"). This transport:
//   - drains whatever is waiting on the port before each request,
//   - then looks for a complete reply (right slave, right function, correct CRC) anywhere in the bytes that arrive,
//     and ignores everything around it,
//   - reopens the port after an I/O error (a USB converter that was unplugged and plugged back in).
//
// Only the serial I/O is replaced; the request framing and CRC come from the library (modbus.RTUClientHandler is
// still the Packager). Only read functions 3 and 4 are understood, so it cannot be used to write to a meter.
type tolerantRTU struct {
	cfg          serial.Config
	replyTimeout time.Duration                             // how long to wait for a valid reply
	open         func(*serial.Config) (serial.Port, error) // replaced in tests

	mu   sync.Mutex
	port serial.Port
}

const (
	rtuPollTimeout = 20 * time.Millisecond // length of one serial read while waiting
	maxDrainReads  = 200                   // upper bound on drain loops (stops a babbling line from hanging us)
	crcSize        = 2
	exceptionSize  = 5 // slave, function|0x80, code, crc(2)
)

func newTolerantRTU(bus BusConfig, replyTimeout time.Duration) *tolerantRTU {
	return &tolerantRTU{
		cfg: serial.Config{
			Address:  bus.Port,
			BaudRate: bus.Baudrate,
			DataBits: bus.DataBits,
			StopBits: bus.StopBits,
			Parity:   bus.Parity,
			Timeout:  rtuPollTimeout,
		},
		replyTimeout: replyTimeout,
		open:         serial.Open,
	}
}

// Open opens the serial port. Calling it on an open port does nothing.
func (t *tolerantRTU) Open() error {
	t.mu.Lock()
	defer t.mu.Unlock()
	return t.openLocked()
}

func (t *tolerantRTU) openLocked() error {
	if t.port != nil {
		return nil
	}
	port, err := t.open(&t.cfg)
	if err != nil {
		return err
	}
	t.port = port
	return nil
}

// Close closes the serial port.
func (t *tolerantRTU) Close() error {
	t.mu.Lock()
	defer t.mu.Unlock()
	return t.closeLocked()
}

func (t *tolerantRTU) closeLocked() error {
	if t.port == nil {
		return nil
	}
	err := t.port.Close()
	t.port = nil
	return err
}

// Send writes one request and returns the first valid reply frame. It implements modbus.Transporter.
func (t *tolerantRTU) Send(request []byte) ([]byte, error) {
	t.mu.Lock()
	defer t.mu.Unlock()
	if len(request) < 4 {
		return nil, fmt.Errorf("modbus: request too short (%d bytes)", len(request))
	}
	if err := t.openLocked(); err != nil {
		return nil, fmt.Errorf("serial: cannot open %s: %w", t.cfg.Address, err)
	}
	t.drainLocked()
	if _, err := t.port.Write(request); err != nil {
		t.closeLocked() // reopen on the next request (converter unplugged and replugged)
		return nil, fmt.Errorf("serial: write: %w", err)
	}

	slave, function := request[0], request[1]
	var received []byte
	chunk := make([]byte, 64)
	deadline := time.Now().Add(t.replyTimeout)
	for time.Now().Before(deadline) {
		n, err := t.port.Read(chunk)
		if n > 0 {
			received = append(received, chunk[:n]...)
			if frame := findReplyFrame(received, slave, function); frame != nil {
				return frame, nil
			}
		}
		if err != nil && !errors.Is(err, serial.ErrTimeout) {
			t.closeLocked()
			return nil, fmt.Errorf("serial: read: %w", err)
		}
	}
	if len(received) == 0 {
		return nil, serial.ErrTimeout
	}
	return nil, fmt.Errorf("serial: no valid reply from slave %d (got %d bytes: % x)", slave, len(received), received)
}

// drainLocked throws away bytes already waiting on the port (stray noise, a late reply to an earlier request).
func (t *tolerantRTU) drainLocked() {
	buf := make([]byte, 256)
	for i := 0; i < maxDrainReads; i++ {
		n, err := t.port.Read(buf)
		if n == 0 || err != nil {
			if n > 0 {
				slog.Debug("rtu: drained stale bytes", "port", t.cfg.Address, "bytes", n)
			}
			return
		}
		slog.Debug("rtu: drained stale bytes", "port", t.cfg.Address, "bytes", n)
	}
}

// findReplyFrame looks through buf for a complete, CRC-correct reply from `slave` to `function` (a normal reply, or
// the exception reply function|0x80) and returns a copy of it, or nil if there is none yet. Bytes before, between
// and after the frame are ignored. Only functions 3 and 4 (read registers) are recognised.
func findReplyFrame(buf []byte, slave, function byte) []byte {
	if function != 3 && function != 4 {
		return nil
	}
	for i := 0; i+1 < len(buf); i++ {
		if buf[i] != slave {
			continue
		}
		var size int
		switch buf[i+1] {
		case function | 0x80:
			size = exceptionSize
		case function:
			if i+2 >= len(buf) {
				continue // byte count not here yet
			}
			size = 3 + int(buf[i+2]) + crcSize
		default:
			continue
		}
		if i+size > len(buf) {
			continue // frame not complete yet
		}
		frame := buf[i : i+size]
		if crc16(frame[:size-crcSize]) == uint16(frame[size-1])<<8|uint16(frame[size-2]) {
			return append([]byte(nil), frame...)
		}
	}
	return nil
}

// crc16 is the Modbus CRC-16 (polynomial 0xA001, start 0xFFFF). In a frame the low byte is sent first.
func crc16(data []byte) uint16 {
	crc := uint16(0xFFFF)
	for _, b := range data {
		crc ^= uint16(b)
		for bit := 0; bit < 8; bit++ {
			if crc&1 != 0 {
				crc = crc>>1 ^ 0xA001
			} else {
				crc >>= 1
			}
		}
	}
	return crc
}
