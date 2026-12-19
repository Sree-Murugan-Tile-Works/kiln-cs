package main

import (
	"flag"
	"log/slog"
	"os"
	"os/signal"
	"syscall"
)

func main() {
	configPath := flag.String("config", "config.yaml", "path to config file")
	flag.Parse()

	// Load configuration
	cfg, err := loadConfig(*configPath)
	if err != nil {
		slog.Error("failed to load config", "err", err)
		os.Exit(1)
	}

	// Set up logging
	setupLogging(cfg.Logging)
	slog.Info("kiln-gateway starting",
		"east_port", cfg.Serial.East.Port,
		"west_port", cfg.Serial.West.Port,
		"labjacks", len(cfg.LabJack),
		"tcp_listen", cfg.ModbusTCP.Listen,
		"push_url", cfg.Push.URL,
	)

	// Shared store — single source of truth for latest readings
	store := NewStore()

	// Build the ordered point list (defines TCP register mapping + push order)
	allPoints := buildPointList(cfg)

	// Shutdown signal
	done := make(chan struct{})

	// Start serial pollers (one goroutine per bus)
	eastPoller := &Poller{
		name:     "east",
		bus:      cfg.Serial.East,
		register: cfg.Register,
		polling:  cfg.Polling,
		store:    store,
	}
	go eastPoller.Run(done)

	westPoller := &Poller{
		name:     "west",
		bus:      cfg.Serial.West,
		register: cfg.Register,
		polling:  cfg.Polling,
		store:    store,
	}
	go westPoller.Run(done)

	// Start LabJack pollers (one goroutine per device)
	for _, ljCfg := range cfg.LabJack {
		if !ljCfg.IsEnabled() {
			slog.Info("labjack: disabled in config, not polling", "name", ljCfg.Name)
			continue
		}
		lp := &LabJackPoller{cfg: ljCfg, store: store}
		go lp.Run(done)
	}

	// Start MODBUS TCP server (for DaqFactory)
	tcpSrv := &TCPServer{
		listen:    cfg.ModbusTCP.Listen,
		store:     store,
		allSlaves: allPoints,
		scale:     cfg.Register.Scale,
	}
	go tcpSrv.Run(done)

	// Start HTTP pusher (for VelKilnMaster)
	pusher := &Pusher{
		cfg:       cfg.Push,
		store:     store,
		allSlaves: allPoints,
	}
	go pusher.Run(done)

	// Wait for shutdown signal
	sigCh := make(chan os.Signal, 1)
	signal.Notify(sigCh, syscall.SIGINT, syscall.SIGTERM)
	sig := <-sigCh

	slog.Info("shutting down", "signal", sig)
	close(done)

	// Give goroutines a moment to clean up
	slog.Info("kiln-gateway stopped")
}

func setupLogging(cfg LoggingConfig) {
	var level slog.Level
	switch cfg.Level {
	case "debug":
		level = slog.LevelDebug
	case "warn":
		level = slog.LevelWarn
	case "error":
		level = slog.LevelError
	default:
		level = slog.LevelInfo
	}

	opts := &slog.HandlerOptions{Level: level}

	if cfg.File != "" {
		f, err := os.OpenFile(cfg.File, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0644)
		if err != nil {
			slog.Error("failed to open log file, using stdout", "file", cfg.File, "err", err)
			slog.SetDefault(slog.New(slog.NewTextHandler(os.Stdout, opts)))
			return
		}
		// Log to both file and stdout
		slog.SetDefault(slog.New(slog.NewTextHandler(f, opts)))
	} else {
		slog.SetDefault(slog.New(slog.NewTextHandler(os.Stdout, opts)))
	}
}
