// K4 touchscreen adapter for Pat v1.0.1. One invocation per session.
// The caller provides a private working directory and an isolated HOME.
package main

import (
	"context"
	"crypto/sha256"
	"encoding/base32"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"time"

	"github.com/la5nta/pat/app"
	"github.com/la5nta/pat/cfg"
	"github.com/la5nta/wl2k-go/fbb"
	"github.com/la5nta/wl2k-go/transport/ardop"
	"github.com/n8jja/Pat-Vara/vara"
)

type attachment struct {
	Name string `json:"name"`
	Data []byte `json:"data"`
}
type row struct {
	ID      string       `json:"id"`
	Time    string       `json:"time"`
	Folder  string       `json:"folder"`
	From    string       `json:"from"`
	To      string       `json:"to"`
	CC      string       `json:"cc"`
	Subject string       `json:"subject"`
	Body    string       `json:"body"`
	Files   []attachment `json:"files"`
}
type request struct {
	Action, Call, Grid, Target, Bandwidth, Password string
	Mode                                            string
	UseSaved                                        bool
	ConnectRequests                                 *int
	CWID                                            *bool `json:"cwId"`
	Port                                            int
	Rows                                            []row
}
type result struct {
	Sent     []string  `json:"sent"`
	Inbox    []row     `json:"inbox"`
	Stations []app.RMS `json:"stations,omitempty"`
	Version  string    `json:"version,omitempty"`
}

var callRE = regexp.MustCompile("^[A-Z0-9]{3,7}(-[0-9]{1,2})?$")

func convert(r row, call string) (*fbb.Message, error) {
	if r.From != call || r.Folder != "Outbox" || strings.ContainsAny(r.To+r.CC+r.Subject, "\r\n\x00") {
		return nil, fmt.Errorf("check the sender, address and subject")
	}
	m := fbb.NewMessage(fbb.Private, call)
	// Stable across retries, distinct after an edit. Do not send local IDs as headers.
	raw, _ := json.Marshal(r)
	sum := sha256.Sum256(raw)
	m.Header.Set(fbb.HEADER_MID, base32.StdEncoding.EncodeToString(sum[:])[:12])
	if t, e := time.Parse("2006-01-02 15:04:05", r.Time); e == nil {
		m.SetDate(t)
	}
	m.SetSubject(r.Subject)
	split := func(s string) []string {
		return strings.FieldsFunc(s, func(c rune) bool { return c == ',' || c == ';' || c == ' ' })
	}
	for _, to := range split(r.To) {
		m.AddTo(to)
	}
	for _, cc := range split(r.CC) {
		m.AddCc(cc)
	}
	if err := m.SetBody(r.Body); err != nil {
		return nil, err
	}
	for _, f := range r.Files {
		if f.Name == "" || strings.ContainsAny(f.Name, "/\\\r\n\x00") {
			return nil, fmt.Errorf("invalid filename")
		}
		m.AddFile(fbb.NewFile(f.Name, f.Data))
	}
	return m, m.Validate()
}
func addresses(values []fbb.Address) string {
	var out []string
	for _, v := range values {
		out = append(out, v.String())
	}
	return strings.Join(out, ", ")
}
func collect(a *app.App, ids map[string]string, reply *result) error {
	sent, err := a.Mailbox().Sent()
	if err != nil {
		return err
	}
	for _, m := range sent {
		if id, ok := ids[m.MID()]; ok {
			reply.Sent = append(reply.Sent, id)
		}
	}
	inbox, err := a.Mailbox().Inbox()
	if err != nil {
		return err
	}
	for _, m := range inbox {
		body, err := m.Body()
		if err != nil {
			return err
		}
		sum := sha256.Sum256([]byte(m.MID()))
		r := row{ID: fmt.Sprintf("%x", sum[:16]), Folder: "Inbox", From: m.From().String(), To: addresses(m.To()), CC: addresses(m.Cc()), Subject: m.Subject(), Body: body, Time: m.Date().UTC().Format("2006-01-02 15:04:05"), Files: []attachment{}}
		for _, f := range m.Files() {
			r.Files = append(r.Files, attachment{f.Name(), f.Data()})
		}
		reply.Inbox = append(reply.Inbox, r)
	}
	return nil
}

func handle(ctx context.Context, a *app.App, q request, res *result) error {
	method := app.MethodArdop
	if q.Mode == "VARA HF" {
		method = app.MethodVaraHF
	}
	if q.Action == "stations" {
		var err error
		res.Stations, err = a.ReadRMSList(ctx, true, func(s app.RMS) bool { return s.IsMode(method) && s.Dial > 0 && s.Dial < 30000000 })
		return err
	}
	ids := map[string]string{}
	for _, r := range q.Rows {
		m, err := convert(r, q.Call)
		if err != nil {
			return fmt.Errorf("outbox: %w", err)
		}
		ids[m.MID()] = r.ID
		if q.Action == "stage" {
			if err := a.Mailbox().AddOut(m); err != nil {
				return err
			}
		}
	}
	switch q.Action {
	case "stage":
		return nil
	case "collect":
		return collect(a, ids, res)
	case "probe", "listen", "connect":
		if q.Mode == "Telnet" {
			if q.Action != "connect" || q.Target != "CMS" || q.Password == "" {
				return fmt.Errorf("invalid CMS request")
			}
			if err := app.DoIfElapsed(q.Call, "account-confirmed", 0, func() error { return nil }); err != nil {
				return err
			}
			// Use Pat's fixed CMS alias and secure login. No HF TNC or rig.
			if !a.Connect("telnet") {
				return fmt.Errorf("CMS connection or exchange failed")
			}
			return nil
		}
		if method == app.MethodVaraHF {
			m, err := a.VARAHF()
			if err != nil {
				return fmt.Errorf("VARA HF startup: %w", err)
			}
			if q.Action == "probe" {
				if !m.Ping() {
					return fmt.Errorf("VARA HF startup: no reply")
				}
				res.Version = "XaraNext 1.3.0"
				return nil
			}
		} else {
			modem, err := a.ARDOP()
			if err != nil {
				return err
			}
			res.Version, err = modem.Version()
			if err != nil {
				return err
			}
			if q.Action == "probe" {
				return modem.Ping()
			}
		}
		if q.Action == "listen" {
			a.Listen(method)
			<-ctx.Done()
			return ctx.Err()
		}
		if !callRE.MatchString(q.Target) {
			return fmt.Errorf("invalid remote callsign")
		}
		// Explicit existing-account/P2P operation on an offline radio. Pat normally
		// consults the CMS account API first, even during a local P2P exchange.
		err := app.DoIfElapsed(q.Call, "account-confirmed", 0, func() error { return nil })
		if err != nil {
			return err
		}
		if method == app.MethodVaraHF {
			if !a.Connect(fmt.Sprintf("varahf:///%s?bw=%s", q.Target, q.Bandwidth)) {
				return fmt.Errorf("VARA HF connection or exchange failed")
			}
			return nil
		}
		// ARQCALL counts the first CONREQ. Use the original K4 limit for
		// requests from older panels instead of the library's default of 10.
		attempts := 3
		if q.ConnectRequests != nil {
			attempts = *q.ConnectRequests
		}
		if attempts < 2 || attempts > 15 {
			return fmt.Errorf("invalid ARDOP call limit")
		}
		uri := fmt.Sprintf("ardop:///%s?bw=%s&connect_requests=%d", q.Target, q.Bandwidth, attempts)
		if !a.Connect(uri) {
			return fmt.Errorf("ARDOP connection or exchange failed")
		}
		return nil
	}
	return fmt.Errorf("unknown request")
}
func run() error {
	var q request
	if err := json.NewDecoder(os.Stdin).Decode(&q); err != nil {
		return err
	}
	if !callRE.MatchString(q.Call) || q.Port < 1024 || q.Port > 65534 {
		return fmt.Errorf("invalid station or port")
	}
	if q.Action == "connect" && q.UseSaved {
		secret, err := recalled(os.Getenv("K4_STORE"), q.Call)
		if err != nil || len(secret) == 0 {
			return fmt.Errorf("saved login unavailable")
		}
		q.Password = string(secret)
		clear(secret)
	}
	conf := cfg.DefaultConfig
	conf.MyCall = q.Call
	conf.Locator = q.Grid
	conf.VersionReportingDisabled = true
	conf.Prediction.Engine = cfg.PredictionEngineDisabled
	addr := fmt.Sprintf("127.0.0.1:%d", q.Port)
	switch q.Mode {
	case "Telnet":
		if q.Action != "stage" && q.Action != "collect" && q.Action != "connect" {
			return fmt.Errorf("unknown CMS action")
		}
	case "VARA HF":
		width := map[string]int{"500": 500, "2300": 2300, "2750": 2750}[q.Bandwidth]
		if width == 0 {
			return fmt.Errorf("invalid VARA HF bandwidth")
		}
		conf.VaraHF = cfg.VaraConfig{Addr: addr, Bandwidth: width}
		// One adapter process per session. Set this before Pat opens its sockets.
		vara.K4CWID = q.CWID == nil || *q.CWID
	case "", "ARDOP":
		conf.Ardop.Addr = addr
		// Older panels and existing mailboxes have no CW ID preference.
		conf.Ardop.CWID = q.CWID == nil || *q.CWID
		bw, err := ardop.BandwidthFromString(q.Bandwidth)
		if err != nil {
			return err
		}
		conf.Ardop.ARQBandwidth = bw
	default:
		return fmt.Errorf("unknown transport")
	}
	if err := app.WriteConfig(conf, "config.json"); err != nil {
		return err
	}
	if q.Password != "" {
		if err := os.Setenv("PAT_SECURELOGINPASSWORD", q.Password); err != nil {
			return err
		}
	}
	root, err := os.Getwd()
	if err != nil {
		return err
	}
	a := app.New(app.Options{MailboxPath: filepath.Join(root, "mailbox"), FormsPath: filepath.Join(root, "forms"), ConfigPath: "config.json", LogPath: os.DevNull, EventLogPath: "events.jsonl", PrehooksPath: filepath.Join(root, "prehooks")})
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	res := result{Sent: []string{}, Inbox: []row{}}
	var failure error
	a.Run(ctx, app.Command{Str: "k4", MayConnect: q.Action == "connect" || q.Action == "listen", HandleFunc: func(ctx context.Context, a *app.App, args []string) {
		if q.Password != "" && a.Config().SecureLoginPassword != q.Password {
			failure = fmt.Errorf("credential setup failed")
			return
		}
		failure = handle(ctx, a, q, &res)
	}}, nil)
	a.Close()
	if failure != nil {
		return failure
	}
	data, err := json.Marshal(res)
	if err != nil {
		return err
	}
	return os.WriteFile("result.json", data, 0600)
}
func main() {
	if len(os.Args) == 2 && os.Args[1] == "--panel" {
		if panel() != nil {
			os.Exit(1)
		}
		return
	}
	if err := run(); err != nil {
		log.Fatal(err)
	}
}
