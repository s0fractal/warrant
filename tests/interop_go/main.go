// Warrant's in-toto envelopes read by the Go libraries of in-toto and witness (docs/INTOTO.md, "What verifies with what").
// Run by tests/intoto_interop.py, never in CI. It knows nothing of Warrant: a key, an envelope, the digest it should be about.
//
//	go run . KEY.pem KEYID SHA256 ENVELOPE.json
//
// KEYID: the id the key is given under, "" for none. go-securesystemslib passes over a signature whose keyid is another than the key's own,
// and makes up an id where none was given, so a key given under none verifies no envelope that names one.
//
// One line for each library: its name, then "verified" or why it refused.
package main

import (
	"bytes"
	"context"
	"crypto/ed25519"
	"crypto/x509"
	"encoding/json"
	"encoding/pem"
	"errors"
	"fmt"
	"os"

	itav1 "github.com/in-toto/attestation/go/v1"
	"github.com/in-toto/go-witness/cryptoutil"
	wdsse "github.com/in-toto/go-witness/dsse"
	wintoto "github.com/in-toto/go-witness/intoto"
	"github.com/in-toto/in-toto-golang/in_toto"
	"github.com/secure-systems-lab/go-securesystemslib/dsse"
	"github.com/secure-systems-lab/go-securesystemslib/signerverifier"
	"google.golang.org/protobuf/encoding/protojson"
)

var errSubject = errors.New("no subject has the digest asked for")

// inTotoGolang: the envelope as in-toto-golang verifies one (its Envelope.VerifySignature is this verifier over this signer), and the
// statement as in-toto's own Go bindings validate it.
func inTotoGolang(pub ed25519.PublicKey, keyid, digest string, raw []byte) error {
	sv, err := signerverifier.NewED25519SignerVerifierFromSSLibKey(&signerverifier.SSLibKey{KeyID: keyid, KeyType: "ed25519", Scheme: "ed25519",
		KeyVal: signerverifier.KeyVal{Public: fmt.Sprintf("%x", []byte(pub))}})
	if err != nil {
		return err
	}
	ev, err := dsse.NewEnvelopeVerifier(sv)
	if err != nil {
		return err
	}
	var env dsse.Envelope
	if err := json.Unmarshal(raw, &env); err != nil {
		return err
	}
	if env.PayloadType != in_toto.PayloadType {
		return in_toto.ErrInvalidPayloadType
	}
	if _, err := ev.Verify(context.Background(), &env); err != nil {
		return err
	}
	payload, err := env.DecodeB64Payload()
	if err != nil {
		return err
	}
	st := &itav1.Statement{}
	if err := protojson.Unmarshal(payload, st); err != nil {
		return err
	}
	if err := st.Validate(); err != nil {
		return err
	}
	for _, s := range st.GetSubject() {
		if s.GetDigest()["sha256"] == digest {
			return nil
		}
	}
	return errSubject
}

// goWitness: the envelope and the statement as witness reads them, before it asks for a collection of its own.
func goWitness(pub ed25519.PublicKey, digest string, raw []byte) error {
	var env wdsse.Envelope
	if err := json.Unmarshal(raw, &env); err != nil {
		return err
	}
	if _, err := env.Verify(wdsse.VerifyWithVerifiers(cryptoutil.NewED25519Verifier(pub))); err != nil {
		return err
	}
	if env.PayloadType != wintoto.PayloadType {
		return errors.New("another payload type")
	}
	var st wintoto.Statement
	if err := json.NewDecoder(bytes.NewReader(env.Payload)).Decode(&st); err != nil {
		return err
	}
	for _, s := range st.Subject {
		if s.Digest["sha256"] == digest {
			return nil
		}
	}
	return errSubject
}

func main() {
	if len(os.Args) != 5 {
		fmt.Fprintln(os.Stderr, "usage: interop_go KEY.pem KEYID SHA256 ENVELOPE.json")
		os.Exit(2)
	}
	text, err := os.ReadFile(os.Args[1])
	fatal(err)
	block, _ := pem.Decode(text)
	if block == nil {
		fatal(errors.New("the key is no PEM"))
	}
	key, err := x509.ParsePKIXPublicKey(block.Bytes)
	fatal(err)
	pub, ok := key.(ed25519.PublicKey)
	if !ok {
		fatal(errors.New("the key is no Ed25519 key"))
	}
	raw, err := os.ReadFile(os.Args[4])
	fatal(err)
	say("in-toto-golang", inTotoGolang(pub, os.Args[2], os.Args[3], raw))
	say("go-witness", goWitness(pub, os.Args[3], raw))
	_, err = in_toto.LoadMetadata(os.Args[4])
	say("in-toto-golang LoadMetadata", err)
}

func say(name string, err error) {
	if err == nil {
		fmt.Printf("%s: verified\n", name)
	} else {
		fmt.Printf("%s: refused: %v\n", name, err)
	}
}

func fatal(err error) {
	if err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
}
