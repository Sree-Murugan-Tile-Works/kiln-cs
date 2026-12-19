package main

import (
	"encoding/binary"
	"fmt"
	"log/slog"
	"net"
)

// TCPServer serves a MODBUS TCP interface so DaqFactory can read temperatures
// from sequential holding registers (0..N) on unit ID 1.
//
// Register mapping: register N = point allSlaves[N]
// DaqFactory reads holding registers via function code 3.
type TCPServer struct {
	listen    string
	store     *Store
	allSlaves []int   // ordered list of all slave addresses (defines register mapping)
	scale     float64 // register.scale from config
}

// Run starts the MODBUS TCP listener. Blocks until the done channel is closed.
func (s *TCPServer) Run(done <-chan struct{}) {
	ln, err := net.Listen("tcp", s.listen)
	if err != nil {
		slog.Error("tcpserver: failed to listen", "addr", s.listen, "err", err)
		return
	}
	slog.Info("tcpserver: listening", "addr", s.listen, "registers", len(s.allSlaves))

	// Close listener when done signal received
	go func() {
		<-done
		ln.Close()
	}()

	for {
		conn, err := ln.Accept()
		if err != nil {
			select {
			case <-done:
				slog.Info("tcpserver: stopped")
				return
			default:
				slog.Warn("tcpserver: accept error", "err", err)
				continue
			}
		}
		go s.handleConn(conn)
	}
}

// handleConn processes MODBUS TCP frames from one client connection.
func (s *TCPServer) handleConn(conn net.Conn) {
	defer conn.Close()
	buf := make([]byte, 260) // max MODBUS TCP frame

	for {
		// Read MBAP header (7 bytes) + PDU
		n, err := conn.Read(buf)
		if err != nil {
			return // client disconnected
		}
		if n < 12 {
			continue // too short for a valid request
		}

		// MBAP header
		txID := binary.BigEndian.Uint16(buf[0:2])
		// proto := binary.BigEndian.Uint16(buf[2:4]) // always 0 for MODBUS
		// length := binary.BigEndian.Uint16(buf[4:6])
		// unitID := buf[6]

		// PDU
		funcCode := buf[7]
		if funcCode != 3 {
			// Only support Read Holding Registers (FC 3)
			s.sendException(conn, txID, funcCode, 0x01) // illegal function
			continue
		}

		startReg := binary.BigEndian.Uint16(buf[8:10])
		numRegs := binary.BigEndian.Uint16(buf[10:12])

		if int(startReg)+int(numRegs) > len(s.allSlaves) {
			s.sendException(conn, txID, funcCode, 0x02) // illegal data address
			continue
		}

		if numRegs > 125 {
			s.sendException(conn, txID, funcCode, 0x02)
			continue
		}

		// Build response: read requested registers from store
		byteCount := numRegs * 2
		resp := make([]byte, 9+byteCount)

		// MBAP header
		binary.BigEndian.PutUint16(resp[0:2], txID)
		binary.BigEndian.PutUint16(resp[2:4], 0) // protocol ID
		binary.BigEndian.PutUint16(resp[4:6], uint16(3+byteCount))
		resp[6] = buf[6] // echo unit ID

		// PDU
		resp[7] = funcCode
		resp[8] = byte(byteCount)

		for i := uint16(0); i < numRegs; i++ {
			regIdx := int(startReg + i)
			point := s.allSlaves[regIdx]
			val := s.store.GetTempU16(point, s.scale)
			binary.BigEndian.PutUint16(resp[9+i*2:11+i*2], val)
		}

		conn.Write(resp)
	}
}

// sendException sends a MODBUS exception response.
func (s *TCPServer) sendException(conn net.Conn, txID uint16, funcCode byte, exCode byte) {
	resp := make([]byte, 9)
	binary.BigEndian.PutUint16(resp[0:2], txID)
	binary.BigEndian.PutUint16(resp[2:4], 0)
	binary.BigEndian.PutUint16(resp[4:6], 3)
	resp[6] = 1               // unit ID
	resp[7] = funcCode | 0x80 // error flag
	resp[8] = exCode
	conn.Write(resp)
}

// buildPointList creates the ordered list of all point IDs from all data sources.
// This defines the TCP register mapping and the push payload order.
func buildPointList(cfg *Config) []int {
	seen := make(map[int]bool)
	var points []int

	// East bus first (points 1-30, 61), then west bus (points 31-60)
	for _, s := range cfg.Serial.East.Slaves {
		if !seen[s] {
			points = append(points, s)
			seen[s] = true
		}
	}
	for _, s := range cfg.Serial.West.Slaves {
		if !seen[s] {
			points = append(points, s)
			seen[s] = true
		}
	}

	// LabJack channels
	for _, lj := range cfg.LabJack {
		for _, ch := range lj.Channels {
			if !seen[ch.Point] {
				points = append(points, ch.Point)
				seen[ch.Point] = true
			}
		}
	}

	// Log the register map
	for i, s := range points {
		slog.Debug("tcpserver: register map", "register", i, "point", s)
	}
	slog.Info(fmt.Sprintf("tcpserver: %d points mapped", len(points)))

	return points
}
