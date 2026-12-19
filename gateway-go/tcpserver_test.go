package main

import (
	"encoding/binary"
	"io"
	"net"
	"testing"
	"time"
)

// roundTrip sends one request frame through handleConn (over an in-memory pipe) and returns the reply.
func roundTrip(t *testing.T, s *TCPServer, request []byte) []byte {
	t.Helper()
	client, server := net.Pipe()
	go s.handleConn(server)
	defer client.Close()
	_ = client.SetDeadline(time.Now().Add(2 * time.Second))
	if _, err := client.Write(request); err != nil {
		t.Fatal(err)
	}
	buf := make([]byte, 300)
	n, err := client.Read(buf)
	if err != nil && err != io.EOF {
		t.Fatalf("no reply: %v", err)
	}
	return buf[:n]
}

func request(function byte, start, quantity uint16) []byte {
	frame := make([]byte, 12)
	binary.BigEndian.PutUint16(frame[0:2], 7) // transaction id
	binary.BigEndian.PutUint16(frame[4:6], 6)
	frame[6] = 1 // unit id
	frame[7] = function
	binary.BigEndian.PutUint16(frame[8:10], start)
	binary.BigEndian.PutUint16(frame[10:12], quantity)
	return frame
}

func testServer() *TCPServer {
	store := NewStore()
	store.Set(1, 292.7)
	store.Set(2, 280)
	store.SetError(3, "no reply")
	store.Set(61, 20)
	return &TCPServer{store: store, allSlaves: []int{1, 2, 3, 61, 31}, scale: 1.0}
}

func TestReadsRegistersInPointOrder(t *testing.T) {
	reply := roundTrip(t, testServer(), request(3, 0, 5))
	if len(reply) != 9+10 || reply[7] != 3 || reply[8] != 10 {
		t.Fatalf("unexpected reply: % x", reply)
	}
	if binary.BigEndian.Uint16(reply[0:2]) != 7 || reply[6] != 1 {
		t.Error("transaction id and unit id must be echoed")
	}
	want := []uint16{292, 280, 0, 20, 0} // truncated; failed and never-read points are 0
	for i, w := range want {
		if got := binary.BigEndian.Uint16(reply[9+2*i:]); got != w {
			t.Errorf("register %d = %d, want %d", i, got, w)
		}
	}
}

func TestOtherFunctionsGetIllegalFunction(t *testing.T) {
	for _, fn := range []byte{1, 4, 5, 6, 16} {
		reply := roundTrip(t, testServer(), request(fn, 0, 1))
		if len(reply) != 9 || reply[7] != fn|0x80 || reply[8] != 0x01 {
			t.Errorf("function %d: reply % x", fn, reply)
		}
	}
}

func TestOutOfRangeGetsIllegalAddress(t *testing.T) {
	for _, c := range [][2]uint16{{5, 1}, {4, 2}, {0, 6}} {
		reply := roundTrip(t, testServer(), request(3, c[0], c[1]))
		if len(reply) != 9 || reply[7] != 0x83 || reply[8] != 0x02 {
			t.Errorf("start %d qty %d: reply % x", c[0], c[1], reply)
		}
	}
}

func TestRunServesOverARealSocketAndStopsWhenDone(t *testing.T) {
	s := testServer()
	l, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	addr := l.Addr().String()
	l.Close()
	s.listen = addr
	done := make(chan struct{})
	finished := make(chan struct{})
	go func() { s.Run(done); close(finished) }()

	var conn net.Conn
	for i := 0; i < 50; i++ { // wait for the listener
		if conn, err = net.Dial("tcp", addr); err == nil {
			break
		}
		time.Sleep(20 * time.Millisecond)
	}
	if err != nil {
		t.Fatalf("server did not start: %v", err)
	}
	_ = conn.SetDeadline(time.Now().Add(2 * time.Second))
	conn.Write(request(3, 0, 2))
	buf := make([]byte, 64)
	n, _ := conn.Read(buf)
	conn.Close()
	if n != 13 || binary.BigEndian.Uint16(buf[9:11]) != 292 {
		t.Errorf("bad reply over the socket: % x", buf[:n])
	}
	close(done)
	select {
	case <-finished:
	case <-time.After(3 * time.Second):
		t.Error("Run did not return after done was closed")
	}
}
