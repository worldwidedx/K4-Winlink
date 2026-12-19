//go:build k4loopback

// Test-only local B2F peer. Production builds exclude this entire file.
package main

import (
	"fmt"
	"github.com/la5nta/pat/cfg"
	"github.com/la5nta/wl2k-go/fbb"
	peerbox "github.com/la5nta/wl2k-go/mailbox"
	"github.com/la5nta/wl2k-go/transport/telnet"
	"os"
	"time"
)

func init() {
	ln, err := telnet.Listen("127.0.0.1:0")
	if err != nil {
		panic(err)
	}
	cfg.DefaultConfig.ConnectAliases["telnet"] = "telnet://{mycall}:CMSTelnet@" + ln.Addr().String() + "/wl2k"
	go func() {
		box := peerbox.NewDirHandler("local-peer", false)
		if err := box.Prepare(); err != nil {
			panic(err)
		}
		msg := fbb.NewMessage(fbb.Private, "WL2K")
		msg.AddTo("N0ABC")
		msg.SetSubject("Return test")
		if err := msg.SetBody("Local server reply"); err != nil {
			panic(err)
		}
		msg.AddFile(fbb.NewFile("arrival.txt", []byte("test bytes")))
		if err := box.AddOut(msg); err != nil {
			panic(err)
		}
		conn, err := ln.Accept()
		if err != nil {
			panic(err)
		}
		defer ln.Close()
		defer conn.Close()
		if conn.(*telnet.Conn).RemoteCall() != "N0ABC" {
			panic("unexpected station")
		}
		conn.SetDeadline(time.Now().Add(20 * time.Second))
		s := fbb.NewSession("WL2K", "N0ABC", "", box)
		s.IsMaster(true)
		if _, err := s.Exchange(conn); err != nil {
			fmt.Fprintln(os.Stderr, err)
		}
	}()
}
