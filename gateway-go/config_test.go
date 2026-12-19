package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// minimalConfig is the smallest valid file; tests add or break one thing at a time.
const minimalConfig = `
serial:
  east:
    port: "/dev/null"
    slaves: [1, 2, 25]
    slave_overrides:
      25: {address: 256}
  west:
    port: "/dev/null"
    slaves: [31, 32]
`

func writeConfig(t *testing.T, body string) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "config.yaml")
	if err := os.WriteFile(path, []byte(body), 0o600); err != nil {
		t.Fatal(err)
	}
	return path
}

func TestMinimalConfigGetsOldDefaults(t *testing.T) {
	cfg, err := loadConfig(writeConfig(t, minimalConfig))
	if err != nil {
		t.Fatal(err)
	}
	if cfg.Serial.East.Baudrate != 9600 || cfg.Serial.East.Parity != "E" || cfg.Serial.East.DataBits != 8 || cfg.Serial.East.StopBits != 1 {
		t.Errorf("serial defaults wrong: %+v", cfg.Serial.East)
	}
	if cfg.Register.Address != 128 || cfg.Register.FunctionCode != 3 || cfg.Register.Scale != 1.0 {
		t.Errorf("register defaults wrong: %+v", cfg.Register)
	}
	if cfg.Polling.IntervalS != 60 || cfg.Polling.TimeoutMs != 500 || cfg.Polling.Retries != 1 {
		t.Errorf("polling defaults wrong: %+v", cfg.Polling)
	}
	if cfg.ModbusTCP.Listen != "0.0.0.0:502" {
		t.Errorf("tcp default wrong: %s", cfg.ModbusTCP.Listen)
	}
}

func TestEmptyPushURLIsAllowedAndSwitchesPushOff(t *testing.T) {
	cfg, err := loadConfig(writeConfig(t, minimalConfig+"push:\n  url: \"\"\n"))
	if err != nil {
		t.Fatalf("an empty push url must be accepted: %v", err)
	}
	if cfg.Push.URL != "" {
		t.Errorf("url should stay empty, got %q", cfg.Push.URL)
	}
}

func TestPushURLMustBeHTTP(t *testing.T) {
	_, err := loadConfig(writeConfig(t, minimalConfig+"push:\n  url: \"ftp://example\"\n"))
	if err == nil || !strings.Contains(err.Error(), "http") {
		t.Errorf("want an http error, got %v", err)
	}
}

func TestAPIKeyFromEnvironmentOverridesFile(t *testing.T) {
	path := writeConfig(t, minimalConfig+"push:\n  url: \"https://example/x\"\n  api_key: \"from-file\"\n")
	t.Setenv("KILN_GATEWAY_API_KEY", "")
	cfg, _ := loadConfig(path)
	if cfg.Push.APIKey != "from-file" {
		t.Errorf("got %q", cfg.Push.APIKey)
	}
	t.Setenv("KILN_GATEWAY_API_KEY", "from-env")
	cfg, _ = loadConfig(path)
	if cfg.Push.APIKey != "from-env" {
		t.Errorf("got %q", cfg.Push.APIKey)
	}
}

func TestInvalidConfigsAreRefused(t *testing.T) {
	cases := map[string]string{
		"missing file contents":  "",
		"no source":              "polling:\n  interval_s: 60\n",
		"east without slaves":    "serial:\n  east:\n    port: /dev/null\n",
		"labjack without host":   "labjack:\n  - name: x\n    channels: [{point: 1, register: 7000}]\n",
		"labjack no channels":    "labjack:\n  - name: x\n    host: \"1.2.3.4:502\"\n",
		"yaml that is not yaml":  "serial: [unclosed",
	}
	for name, body := range cases {
		if _, err := loadConfig(writeConfig(t, body)); err == nil {
			t.Errorf("%s: expected an error", name)
		}
	}
	if _, err := loadConfig(filepath.Join(t.TempDir(), "absent.yaml")); err == nil {
		t.Error("a missing file must be an error")
	}
}

func TestLabJackEnabledDefaultsToTrueAndCanBeSwitchedOff(t *testing.T) {
	body := minimalConfig + `
labjack:
  - name: on_by_default
    host: "1.2.3.4:502"
    channels: [{point: 100, register: 7000}]
  - name: off
    enabled: false
    host: "1.2.3.5:502"
    channels: [{point: 200, register: 7000}]
`
	cfg, err := loadConfig(writeConfig(t, body))
	if err != nil {
		t.Fatal(err)
	}
	if !cfg.LabJack[0].IsEnabled() || cfg.LabJack[1].IsEnabled() {
		t.Errorf("enabled flags wrong: %v %v", cfg.LabJack[0].IsEnabled(), cfg.LabJack[1].IsEnabled())
	}
	if cfg.LabJack[0].PollIntervalS != 30 || cfg.LabJack[0].TimeoutMs != 2000 {
		t.Errorf("labjack defaults wrong: %+v", cfg.LabJack[0])
	}
}

func TestPointListOrderIsEastWestThenLabJackWithoutDuplicates(t *testing.T) {
	body := minimalConfig + `
labjack:
  - name: lj
    enabled: false
    host: "1.2.3.4:502"
    channels: [{point: 100, register: 7000}, {point: 2, register: 7004}]
`
	cfg, err := loadConfig(writeConfig(t, body))
	if err != nil {
		t.Fatal(err)
	}
	got := buildPointList(cfg)
	want := []int{1, 2, 25, 31, 32, 100} // point 2 appears once; disabled LabJack points still take register places
	if len(got) != len(want) {
		t.Fatalf("got %v want %v", got, want)
	}
	for i := range want {
		if got[i] != want[i] {
			t.Fatalf("got %v want %v", got, want)
		}
	}
}

func TestSlaveOverrideChangesOnlyThatSlave(t *testing.T) {
	cfg, err := loadConfig(writeConfig(t, minimalConfig))
	if err != nil {
		t.Fatal(err)
	}
	p := &Poller{name: "east", bus: cfg.Serial.East, register: cfg.Register}
	if got := p.registerFor(25).Address; got != 256 {
		t.Errorf("slave 25 address = %d, want 256", got)
	}
	if got := p.registerFor(1).Address; got != 128 {
		t.Errorf("slave 1 address = %d, want 128", got)
	}
	if got := p.registerFor(25).FunctionCode; got != 3 {
		t.Errorf("override must inherit the function code, got %d", got)
	}
}

func TestShippedPiConfigLoads(t *testing.T) {
	cfg, err := loadConfig("config.yaml")
	if err != nil {
		t.Fatalf("config.yaml for the Pi must load: %v", err)
	}
	if got := len(buildPointList(cfg)); got != 31+30+7+5 {
		t.Errorf("point count = %d, want 73", got)
	}
	if cfg.Push.URL != "" || cfg.LabJack[0].IsEnabled() || cfg.LabJack[1].IsEnabled() {
		t.Error("the Pi config must have push off and both LabJacks disabled")
	}
	if !strings.Contains(cfg.Serial.East.Port, "IAA5912576") || !strings.Contains(cfg.Serial.West.Port, "IAA5912547") {
		t.Error("serial ports must be the fixed by-id names")
	}
}

func TestOriginalWindowsConfigStillLoadsExceptItsPlaceholderPushURL(t *testing.T) {
	cfg, err := loadConfig("config.windows-original.yaml")
	if err != nil {
		t.Fatalf("the original config must still be accepted: %v", err)
	}
	if cfg.Serial.East.Port != "COM3" || cfg.Serial.West.Port != "COM4" {
		t.Errorf("original ports lost: %s %s", cfg.Serial.East.Port, cfg.Serial.West.Port)
	}
}
