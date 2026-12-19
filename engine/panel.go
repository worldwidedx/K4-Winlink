// Private, one-panel-at-a-time storage. No network listener or credential read API.
package main

import (
	"bufio"
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"encoding/json"
	"errors"
	"io"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"syscall"
)

const (
	loginFile  = "panel/winlink.login"
	keyFile    = "engine/winlink.key"
	mailbox    = "panel/mail.json"
	remoteFile = "engine/remote-auth"
)

// The radio accepts this SHA-384 digest directly. Never return it to a client.
var remoteDigest = regexp.MustCompile("^[0-9a-f]{96}$")

var invalidStore = errors.New("unavailable private storage")

// All three folders belong to the limited account. Never follow a user-supplied link.
func privateDir(path string) bool {
	info, err := os.Lstat(path)
	return err == nil && info.IsDir() && info.Mode().Perm() == 0700 &&
		int(info.Sys().(*syscall.Stat_t).Uid) == os.Geteuid()
}

func readFile(path string, limit int64, private bool) ([]byte, error) {
	f, err := os.OpenFile(path, os.O_RDONLY|syscall.O_NOFOLLOW|syscall.O_NONBLOCK, 0)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	info, err := f.Stat()
	if err != nil || !info.Mode().IsRegular() || info.Size() > limit {
		return nil, invalidStore
	}
	if private && (info.Mode().Perm() != 0600 || int(info.Sys().(*syscall.Stat_t).Uid) != os.Geteuid()) {
		return nil, invalidStore
	}
	data, err := io.ReadAll(io.LimitReader(f, limit+1))
	if int64(len(data)) > limit {
		return nil, invalidStore
	}
	return data, err
}

func syncParent(path string) error {
	d, err := os.Open(filepath.Dir(path))
	if err != nil {
		return err
	}
	defer d.Close()
	return d.Sync()
}

func replaceFile(path string, data []byte) error {
	f, err := os.CreateTemp(filepath.Dir(path), ".pat-*")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if _, err = f.Write(data); err == nil {
		err = f.Sync()
	}
	if e := f.Close(); err == nil {
		err = e
	}
	if err != nil {
		return err
	}
	if err = os.Rename(f.Name(), path); err != nil {
		return err
	}
	return syncParent(path)
}

func loginCipher(root string, create bool) (cipher.AEAD, error) {
	path := filepath.Join(root, keyFile)
	key, err := readFile(path, 32, true)
	if create && errors.Is(err, os.ErrNotExist) {
		key = make([]byte, 32)
		if _, err = rand.Read(key); err == nil {
			err = replaceFile(path, key)
		}
	}
	if err != nil || len(key) != 32 {
		return nil, invalidStore
	}
	defer clear(key)
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	return cipher.NewGCMWithRandomNonce(block)
}

func remember(call, password string) error {
	if !callRE.MatchString(call) || len(password) == 0 || len(password) > 1024 ||
		strings.ContainsAny(password, "\x00\r\n") {
		return invalidStore
	}
	aead, err := loginCipher(".", true)
	if err != nil {
		return err
	}
	return replaceFile(loginFile, aead.Seal(nil, nil, []byte(password), []byte("K4-Pat/1/"+call)))
}

func recalled(root, call string) ([]byte, error) {
	if root == "" || os.Geteuid() == 0 || !privateDir(filepath.Join(root, "panel")) ||
		!privateDir(filepath.Join(root, "engine")) || !callRE.MatchString(call) {
		return nil, invalidStore
	}
	sealed, err := readFile(filepath.Join(root, loginFile), 2048, true)
	if err != nil {
		return nil, err
	}
	aead, err := loginCipher(root, false)
	if err != nil {
		return nil, err
	}
	return aead.Open(nil, nil, sealed, []byte("K4-Pat/1/"+call))
}

func forget() error {
	for _, path := range []string{loginFile, keyFile} {
		if err := os.Remove(path); err != nil && !errors.Is(err, os.ErrNotExist) {
			return err
		}
		if err := syncParent(path); err != nil {
			return err
		}
	}
	return nil
}

type panelRequest struct {
	Op, Call, Password, Name, Digest string
	Mail                             json.RawMessage
}

type answer map[string]any

func respond(q panelRequest) (answer, error) {
	out := answer{"ok": true}
	switch q.Op {
	case "open":
		data, err := readFile(mailbox, 64<<20, true)
		if errors.Is(err, os.ErrNotExist) {
			return out, nil
		}
		if err != nil || !json.Valid(data) {
			return nil, invalidStore
		}
		out["mail"] = json.RawMessage(data)
	case "save":
		if len(q.Mail) == 0 || len(q.Mail) > 64<<20 {
			return nil, invalidStore
		}
		return out, replaceFile(mailbox, q.Mail)
	case "status":
		if _, err := os.Lstat(loginFile); errors.Is(err, os.ErrNotExist) {
			return out, nil
		}
		data, err := recalled(".", q.Call)
		clear(data)
		if err != nil {
			return nil, err
		}
		out["saved"] = true
	case "remember":
		return out, remember(q.Call, q.Password)
	case "forget":
		return out, forget()
	case "remoteStatus":
		data, err := readFile(remoteFile, 96, true)
		if errors.Is(err, os.ErrNotExist) {
			return out, nil
		}
		defer clear(data)
		if err != nil || !remoteDigest.Match(data) {
			return nil, invalidStore
		}
		out["saved"] = true
	case "remoteSave":
		if !remoteDigest.MatchString(q.Digest) {
			return nil, invalidStore
		}
		return out, replaceFile(remoteFile, []byte(q.Digest))
	case "remoteForget":
		if err := os.Remove(remoteFile); err != nil && !errors.Is(err, os.ErrNotExist) {
			return nil, err
		}
		return out, syncParent(remoteFile)
	case "list", "file":
		if !privateDir("attachments") {
			return nil, invalidStore
		}
		if q.Op == "list" {
			entries, err := os.ReadDir("attachments")
			if err != nil {
				return nil, err
			}
			names := []string{}
			for _, e := range entries {
				if e.Type().IsRegular() && !strings.HasPrefix(e.Name(), ".") {
					names = append(names, e.Name())
				}
			}
			out["names"] = names
		} else {
			if q.Name == "" || strings.HasPrefix(q.Name, ".") || filepath.Base(q.Name) != q.Name {
				return nil, invalidStore
			}
			data, err := readFile(filepath.Join("attachments", q.Name), 1<<20, false)
			if err != nil {
				return nil, err
			}
			out["data"] = data
		}
	default:
		return nil, invalidStore
	}
	return out, nil
}

func panel() error {
	if os.Geteuid() == 0 || !privateDir("engine") || !privateDir("panel") {
		return invalidStore
	}
	lock, err := os.Open("panel")
	if err != nil {
		return err
	}
	defer lock.Close()
	if err = syscall.Flock(int(lock.Fd()), syscall.LOCK_EX|syscall.LOCK_NB); err != nil {
		return err
	}
	lines := bufio.NewScanner(os.Stdin)
	lines.Buffer(make([]byte, 4096), 65<<20)
	enc := json.NewEncoder(os.Stdout)
	enc.SetEscapeHTML(false)
	for lines.Scan() {
		var q panelRequest
		if json.Unmarshal(lines.Bytes(), &q) != nil {
			return invalidStore
		}
		clear(lines.Bytes())
		out, err := respond(q)
		if err != nil {
			out = answer{"ok": false}
		}
		if err = enc.Encode(out); err != nil {
			return err
		}
	}
	return lines.Err()
}
