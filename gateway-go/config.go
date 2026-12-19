package main

import (
	"fmt"
	"os"
	"strings"

	"gopkg.in/yaml.v3"
)

// Config holds the full gateway configuration loaded from config.yaml.
type Config struct {
	Serial    SerialConfig    `yaml:"serial"`
	Register  RegisterConfig  `yaml:"register"`
	Polling   PollingConfig   `yaml:"polling"`
	ModbusTCP ModbusTCPConfig `yaml:"modbus_tcp"`
	Push      PushConfig      `yaml:"push"`
	Logging   LoggingConfig   `yaml:"logging"`
	LabJack   []LabJackConfig `yaml:"labjack"`
}

type BusConfig struct {
	Port           string                 `yaml:"port"`            // e.g. "COM3"
	Baudrate       int                    `yaml:"baudrate"`        // e.g. 9600
	Parity         string                 `yaml:"parity"`          // "N", "E", "O"
	DataBits       int                    `yaml:"data_bits"`       // e.g. 8
	StopBits       int                    `yaml:"stop_bits"`       // e.g. 1
	Slaves         []int                  `yaml:"slaves"`          // MODBUS slave addresses
	StaggerMs      int                    `yaml:"stagger_ms"`      // delay between meter reads
	SlaveOverrides map[int]SlaveOverride  `yaml:"slave_overrides"` // per-slave register overrides (slave ID -> override)
}

// SlaveOverride lets a single slave use different register settings than
// the global `register` block. All fields are optional — only the ones
// set here replace the global value; the rest are inherited.
type SlaveOverride struct {
	Address      *uint16  `yaml:"address"`
	FunctionCode *int     `yaml:"function_code"`
	DataType     *string  `yaml:"data_type"`
	Scale        *float64 `yaml:"scale"`
}

type SerialConfig struct {
	East BusConfig `yaml:"east"`
	West BusConfig `yaml:"west"`
}

type RegisterConfig struct {
	Address      uint16  `yaml:"address"`       // holding register address (wire)
	FunctionCode int     `yaml:"function_code"` // 3 = Read Holding Registers
	DataType     string  `yaml:"data_type"`     // "u16"
	Scale        float64 `yaml:"scale"`         // multiplier: 1.0 = raw °C, 0.1 = divide by 10
}

type PollingConfig struct {
	IntervalS  int `yaml:"interval_s"`  // full scan cycle interval
	TimeoutMs  int `yaml:"timeout_ms"`  // per-meter read timeout
	Retries    int `yaml:"retries"`     // retry count on read failure
}

type ModbusTCPConfig struct {
	Listen string `yaml:"listen"` // e.g. "0.0.0.0:502"
}

type PushConfig struct {
	URL       string `yaml:"url"`        // VelKilnMaster endpoint
	APIKey    string `yaml:"api_key"`    // static Bearer token
	IntervalS int    `yaml:"interval_s"` // push interval in seconds
	TimeoutS  int    `yaml:"timeout_s"`  // HTTP timeout
}

type LoggingConfig struct {
	Level string `yaml:"level"` // "debug", "info", "warn", "error"
	File  string `yaml:"file"`  // log file path (empty = stdout only)
}

// LabJackConfig describes one LabJack device connected via Modbus TCP.
type LabJackConfig struct {
	Name       string          `yaml:"name"`            // human-readable label
	Host       string          `yaml:"host"`            // "ip:port" for Modbus TCP
	Channels   []ChannelConfig `yaml:"channels"`        // register→point mapping
	PollIntervalS int          `yaml:"poll_interval_s"` // polling interval in seconds
	TimeoutMs  int             `yaml:"timeout_ms"`      // per-read timeout
	Enabled    *bool           `yaml:"enabled"`         // false = do not poll (its points stay in the register map); default true
}

// IsEnabled reports whether this LabJack should be polled (a missing "enabled" key means yes).
func (lj LabJackConfig) IsEnabled() bool {
	return lj.Enabled == nil || *lj.Enabled
}

// ChannelConfig maps one LabJack analog input to a point ID.
type ChannelConfig struct {
	Point    int    `yaml:"point"`    // integer point ID (e.g. 100 = T_A0)
	Register uint16 `yaml:"register"` // Modbus holding register address (e.g. 7000)
}

func loadConfig(path string) (*Config, error) {
	data, err := os.ReadFile(path)
	if err != nil {
		return nil, fmt.Errorf("read config: %w", err)
	}

	cfg := &Config{
		// Defaults
		Register: RegisterConfig{
			Address:      128,
			FunctionCode: 3,
			DataType:     "u16",
			Scale:        1.0,
		},
		Polling: PollingConfig{
			IntervalS: 60,
			TimeoutMs: 500,
			Retries:   1,
		},
		ModbusTCP: ModbusTCPConfig{
			Listen: "0.0.0.0:502",
		},
		Push: PushConfig{
			IntervalS: 60,
			TimeoutS:  10,
		},
		Logging: LoggingConfig{
			Level: "info",
		},
	}

	if err := yaml.Unmarshal(data, cfg); err != nil {
		return nil, fmt.Errorf("parse config: %w", err)
	}

	// The API key can come from the environment so it never has to sit in a file in the repository.
	if key := os.Getenv("KILN_GATEWAY_API_KEY"); key != "" {
		cfg.Push.APIKey = key
	}

	// Apply defaults
	applyBusDefaults(&cfg.Serial.East)
	applyBusDefaults(&cfg.Serial.West)
	applyLabJackDefaults(cfg)

	if err := validateConfig(cfg); err != nil {
		return nil, err
	}

	return cfg, nil
}

func applyBusDefaults(bus *BusConfig) {
	if bus.Baudrate == 0 {
		bus.Baudrate = 9600
	}
	if bus.Parity == "" {
		bus.Parity = "E"
	}
	if bus.DataBits == 0 {
		bus.DataBits = 8
	}
	if bus.StopBits == 0 {
		bus.StopBits = 1
	}
}

func validateConfig(cfg *Config) error {
	hasSerial := cfg.Serial.East.Port != "" || cfg.Serial.West.Port != ""
	hasLabJack := len(cfg.LabJack) > 0

	if !hasSerial && !hasLabJack {
		return fmt.Errorf("config: at least one data source must be configured (serial or labjack)")
	}
	if cfg.Serial.East.Port != "" && len(cfg.Serial.East.Slaves) == 0 {
		return fmt.Errorf("config: east bus has no slaves")
	}
	if cfg.Serial.West.Port != "" && len(cfg.Serial.West.Slaves) == 0 {
		return fmt.Errorf("config: west bus has no slaves")
	}
	for i, lj := range cfg.LabJack {
		if lj.Host == "" {
			return fmt.Errorf("config: labjack[%d] (%s) has no host", i, lj.Name)
		}
		if len(lj.Channels) == 0 {
			return fmt.Errorf("config: labjack[%d] (%s) has no channels", i, lj.Name)
		}
	}
	// push.url is optional: an empty URL switches the push off (the pusher logs that and returns).
	if cfg.Push.URL != "" && !strings.HasPrefix(cfg.Push.URL, "http://") && !strings.HasPrefix(cfg.Push.URL, "https://") {
		return fmt.Errorf("config: push.url must start with http:// or https://, not %q", cfg.Push.URL)
	}
	return nil
}

// applyLabJackDefaults fills in default values for LabJack configs.
func applyLabJackDefaults(cfg *Config) {
	for i := range cfg.LabJack {
		if cfg.LabJack[i].PollIntervalS == 0 {
			cfg.LabJack[i].PollIntervalS = 30
		}
		if cfg.LabJack[i].TimeoutMs == 0 {
			cfg.LabJack[i].TimeoutMs = 2000
		}
	}
}
