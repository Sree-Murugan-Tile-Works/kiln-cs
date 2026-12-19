package main

import (
	"bytes"
	"errors"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/goburrow/modbus"
	"github.com/goburrow/serial"
)

// The byte strings below were captured from the real east bus on the Pi (2026-12-19) with a read-only probe.
var (
	req1   = []byte{0x01, 0x03, 0x00, 0x80, 0x00, 0x01, 0x85, 0xe2}
	reply1 = []byte{0x01, 0x03, 0x02, 0x01, 0x28, 0xb9, 0xca} // 296 deg C
	reply2 = []byte{0x02, 0x03, 0x02, 0x01, 0x1a, 0x7c, 0x1f} // 282 deg C
	reply3 = []byte{0x03, 0x03, 0x02, 0x00, 0x98, 0xc0, 0x2e} // 152 deg C
	noise  = []byte{0xff, 0xff, 0xff}
)

func cat(parts ...[]byte) []byte { return bytes.Join(parts, nil) }

// fakePort is a scripted serial port: bytes in rx are what the next Read returns; onWrite decides what the line
// answers to each request (and may add noise).
type fakePort struct {
	mu       sync.Mutex
	rx       []byte
	onWrite  func(request []byte) []byte
	writeErr error
	readErr  error
	closed   bool
	writes   [][]byte
}

func (f *fakePort) Open(*serial.Config) error { return nil }
func (f *fakePort) Close() error              { f.mu.Lock(); f.closed = true; f.mu.Unlock(); return nil }
func (f *fakePort) Write(p []byte) (int, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	if f.writeErr != nil {
		return 0, f.writeErr
	}
	f.writes = append(f.writes, append([]byte(nil), p...))
	if f.onWrite != nil {
		f.rx = append(f.rx, f.onWrite(p)...)
	}
	return len(p), nil
}
func (f *fakePort) Read(p []byte) (int, error) {
	f.mu.Lock()
	if f.readErr != nil {
		f.mu.Unlock()
		return 0, f.readErr
	}
	if len(f.rx) == 0 {
		f.mu.Unlock()
		time.Sleep(time.Millisecond)
		return 0, serial.ErrTimeout
	}
	n := copy(p, f.rx)
	f.rx = f.rx[n:]
	f.mu.Unlock()
	return n, nil
}

func linkWith(port *fakePort) *tolerantRTU {
	return &tolerantRTU{
		cfg:          serial.Config{Address: "fake"},
		replyTimeout: 80 * time.Millisecond,
		open:         func(*serial.Config) (serial.Port, error) { return port, nil },
	}
}

func TestCRCMatchesRealFramesFromTheBus(t *testing.T) {
	for _, frame := range [][]byte{req1, reply1, reply2, reply3} {
		body, lo, hi := frame[:len(frame)-2], frame[len(frame)-2], frame[len(frame)-1]
		if got := crc16(body); got != uint16(hi)<<8|uint16(lo) {
			t.Errorf("crc of % x = %04x, frame says %02x%02x", body, got, hi, lo)
		}
	}
}

func TestFindReplyFrame(t *testing.T) {
	corrupt := append([]byte(nil), reply3...)
	corrupt[2] = 0x09 // the corrupted byte count seen on the bus: "03 03 09 00 98 c0 2e"
	wrongCRC := append([]byte(nil), reply1...)
	wrongCRC[3] ^= 0x01
	exception := []byte{0x01, 0x83, 0x02, 0xc0, 0xf1}
	exception = append(exception[:3:3], byte(crc16(exception[:3])), byte(crc16(exception[:3])>>8))

	cases := []struct {
		name string
		buf  []byte
		want []byte
	}{
		{"clean", reply1, reply1},
		{"trailing noise", cat(reply1, noise), reply1},
		{"leading noise", cat(noise, reply1), reply1},
		{"noise both sides", cat([]byte{0xff, 0x01, 0xff}, reply1, noise), reply1},
		{"incomplete", reply1[:5], nil},
		{"wrong slave", reply2, nil},
		{"bad crc", wrongCRC, nil},
		{"corrupted byte count", cat(corrupt, noise), nil},
		{"empty", nil, nil},
		{"only noise", noise, nil},
		{"exception reply", exception, exception},
	}
	for _, c := range cases {
		if got := findReplyFrame(c.buf, 1, 3); !bytes.Equal(got, c.want) {
			t.Errorf("%s: got % x want % x", c.name, got, c.want)
		}
	}
	if findReplyFrame(reply1, 1, 6) != nil || findReplyFrame(reply1, 1, 16) != nil {
		t.Error("write functions must never be recognised")
	}
}

func TestSendReturnsTheReplyAndIgnoresTrailingNoise(t *testing.T) {
	port := &fakePort{onWrite: func([]byte) []byte { return cat(reply1, noise) }}
	got, err := linkWith(port).Send(req1)
	if err != nil || !bytes.Equal(got, reply1) {
		t.Fatalf("got % x err %v", got, err)
	}
}

func TestStaleBytesFromAnEarlierReplyAreDrainedBeforeTheNextRequest(t *testing.T) {
	// This is the exact failure of the unmodified library: noise left over from slave 1 broke slave 2's reply.
	port := &fakePort{rx: cat(noise, []byte{0x1f, 0xc0}), onWrite: func([]byte) []byte { return cat(reply1, noise) }}
	got, err := linkWith(port).Send(req1)
	if err != nil || !bytes.Equal(got, reply1) {
		t.Fatalf("got % x err %v", got, err)
	}
}

func TestSendTimesOutWhenNobodyAnswers(t *testing.T) {
	_, err := linkWith(&fakePort{}).Send(req1)
	if !errors.Is(err, serial.ErrTimeout) {
		t.Errorf("want a serial timeout, got %v", err)
	}
}

func TestSendReportsBytesThatWereNoValidReply(t *testing.T) {
	port := &fakePort{onWrite: func([]byte) []byte { return cat([]byte{0x01, 0x03, 0x09, 0x00, 0x98, 0xc0, 0x2e}, noise) }}
	_, err := linkWith(port).Send(req1)
	if err == nil || !strings.Contains(err.Error(), "no valid reply") || !strings.Contains(err.Error(), "ff ff ff") {
		t.Errorf("error should show the bytes it saw, got %v", err)
	}
}

func TestOnlyTheAddressedSlavesReplyCounts(t *testing.T) {
	port := &fakePort{onWrite: func([]byte) []byte { return reply2 }} // slave 2 answers a request to slave 1
	if _, err := linkWith(port).Send(req1); err == nil {
		t.Error("a reply from another slave must not be accepted")
	}
}

func TestWriteErrorClosesThePortAndTheNextSendReopensIt(t *testing.T) {
	bad := &fakePort{writeErr: errors.New("input/output error")}
	good := &fakePort{onWrite: func([]byte) []byte { return reply1 }}
	opens := 0
	link := &tolerantRTU{cfg: serial.Config{Address: "fake"}, replyTimeout: 80 * time.Millisecond,
		open: func(*serial.Config) (serial.Port, error) {
			opens++
			if opens == 1 {
				return bad, nil
			}
			return good, nil
		}}
	if _, err := link.Send(req1); err == nil || !bad.closed {
		t.Fatalf("first send should fail and close the port: %v closed=%v", err, bad.closed)
	}
	if got, err := link.Send(req1); err != nil || !bytes.Equal(got, reply1) || opens != 2 {
		t.Errorf("second send should reopen and work: % x %v opens=%d", got, err, opens)
	}
}

func TestOpenFailureIsReportedWithThePortName(t *testing.T) {
	link := &tolerantRTU{cfg: serial.Config{Address: "/dev/nothing"}, replyTimeout: time.Millisecond,
		open: func(*serial.Config) (serial.Port, error) { return nil, errors.New("no such file") }}
	if _, err := link.Send(req1); err == nil || !strings.Contains(err.Error(), "/dev/nothing") {
		t.Errorf("got %v", err)
	}
	if link.Open() == nil {
		t.Error("Open must report the failure")
	}
}

func TestReadErrorOtherThanTimeoutClosesThePort(t *testing.T) {
	port := &fakePort{readErr: errors.New("device disconnected")}
	port.onWrite = func([]byte) []byte { return nil }
	// the drain stops at the first error; the read loop then sees the same error and closes the port
	if _, err := linkWith(port).Send(req1); err == nil || !port.closed {
		t.Errorf("want an error and a closed port, got %v closed=%v", err, port.closed)
	}
}

func TestNeverSendsAWriteFunction(t *testing.T) {
	port := &fakePort{}
	// A request for function 6 (write single register) can be sent by a caller, but no reply is ever accepted for it.
	write := []byte{0x01, 0x06, 0x00, 0x80, 0x00, 0x01, 0x00, 0x00}
	port.onWrite = func([]byte) []byte { return write }
	if _, err := linkWith(port).Send(write); err == nil {
		t.Error("write functions must not produce an accepted reply")
	}
}

// End to end through the real goburrow client: this is how the poller uses the transport.
func TestClientReadsTemperatureThroughNoisyLine(t *testing.T) {
	replies := map[byte][]byte{1: reply1, 2: reply2, 3: reply3}
	port := &fakePort{}
	port.onWrite = func(req []byte) []byte {
		if r, ok := replies[req[0]]; ok {
			return cat(r, noise, noise) // good reply, then the stray bytes that broke the stock library
		}
		return nil
	}
	handler := modbus.NewRTUClientHandler("fake")
	client := modbus.NewClient2(handler, linkWith(port))

	for _, c := range []struct {
		slave byte
		want  uint16
	}{{1, 296}, {2, 282}, {3, 152}, {1, 296}} {
		handler.SlaveId = c.slave
		got, err := client.ReadHoldingRegisters(128, 1)
		if err != nil {
			t.Fatalf("slave %d: %v", c.slave, err)
		}
		if v := uint16(got[0])<<8 | uint16(got[1]); v != c.want {
			t.Errorf("slave %d: got %d want %d", c.slave, v, c.want)
		}
	}
	handler.SlaveId = 9 // a meter that is not there
	if _, err := client.ReadHoldingRegisters(128, 1); err == nil {
		t.Error("a silent meter must be an error")
	}
	for _, w := range port.writes {
		if w[1] != 3 {
			t.Errorf("only function 3 may be written, saw %d", w[1])
		}
	}
}
