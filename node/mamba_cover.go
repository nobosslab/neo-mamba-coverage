// SPDX-License-Identifier: Apache-2.0
// Added to a temporary copy of pkg/core/interop. For isolated tests only.
package interop

import (
	"bytes"
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"sync"
	"sync/atomic"

	"github.com/nspcc-dev/neo-go/pkg/util"
	"github.com/nspcc-dev/neo-go/pkg/vm"
	"github.com/nspcc-dev/neo-go/pkg/vm/opcode"
)

type mambaInstruction struct {
	Offset int    `json:"offset"`
	Opcode string `json:"opcode"`
}

type mambaProfile struct {
	script []byte
	seen   []atomic.Bool
	file   *os.File
}

// Write the layout once per test node. sctesting kills the process on
// teardown, so no hit can depend on a deferred flush or a shutdown hook.
var mambaCoverage = sync.OnceValue(func() *mambaProfile {
	dir := os.Getenv("NEO_MAMBA_COVER_DIR")
	if dir == "" {
		return nil
	}
	script, err := os.ReadFile(filepath.Join(dir, "script.bin"))
	if err != nil || len(script) == 0 {
		log.Fatalf("mamba coverage: cannot read a nonempty target script (%v)", err)
	}

	var layout []mambaInstruction
	for parser := vm.NewContext(script); parser.NextIP() < len(script); {
		start := parser.NextIP()
		op, _, err := parser.Next()
		if err != nil {
			log.Fatalf("mamba coverage: invalid instruction at %d: %v", start, err)
		}
		layout = append(layout, mambaInstruction{start, op.String()})
	}

	file, err := os.CreateTemp(dir, "node-*.jsonl")
	if err != nil {
		log.Fatal("mamba coverage: ", err)
	}
	err = json.NewEncoder(file).Encode(map[string]any{
		"format": 1,
		"sha256": fmt.Sprintf("%x", sha256.Sum256(script)),
		"layout": layout,
	})
	if err != nil {
		log.Fatal("mamba coverage: ", err)
	}
	return &mambaProfile{script, make([]atomic.Bool, len(script)), file}
})

func attachMambaCoverage(v *vm.VM) {
	p := mambaCoverage()
	if p == nil {
		return
	}
	// A VM runs one instruction stream at a time. The shared hit set and
	// output file also serve other VMs in the same process.
	var last *vm.Context
	var target bool
	v.SetOnExecHook(func(_ util.Uint160, offset int, _ opcode.Opcode) {
		ctx := v.Context()
		if ctx != last {
			last = ctx
			target = ctx.GetNEF() != nil && bytes.Equal(ctx.Program(), p.script)
		}
		// Next() synthesizes a RET at EOF. It has no bytecode position.
		if !target || offset < 0 || offset >= len(p.script) || p.seen[offset].Swap(true) {
			return
		}
		if _, err := fmt.Fprintln(p.file, offset); err != nil {
			log.Fatal("mamba coverage: ", err)
		}
	})
}
