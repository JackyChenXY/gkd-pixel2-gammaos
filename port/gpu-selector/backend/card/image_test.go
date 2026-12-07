// SPDX-License-Identifier: Apache-2.0
package card

import (
	"bytes"
	"os"
	"testing"

	"pixel2/gpu/profile"
	"pixel2/gpu/slot"
)

func TestPersonalImageFirstBoot(t *testing.T) {
	selection := firstBootSelection()
	if selection.offset != 319488*512+8192 {
		t.Fatalf("unexpected driver selection offset %d", selection.offset)
	}
	// Exercise the production converter on the control sector alone.
	selection.offset = 0
	var got bytes.Buffer
	factory := slot.Sector(slot.Blank)
	if err := convert(bytes.NewReader(factory), &got, int64(len(factory)), []change{selection}); err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(got.Bytes(), slot.Sector(slot.Kept)) {
		t.Fatal("a freshly prepared personal image must boot Mali with automatic fallback")
	}
}

// With local inputs, check the actual patch list used by Prepare.
func TestReferenceImageDriverSelection(t *testing.T) {
	packPath, apkPath := os.Getenv("PIXEL2_MALI_ZIP"), os.Getenv("PIXEL2_AT4K_APK")
	if packPath == "" || apkPath == "" {
		t.Skip("set PIXEL2_MALI_ZIP and PIXEL2_AT4K_APK to locally verified inputs")
	}
	pack, err := os.Open(packPath)
	if err != nil {
		t.Fatal(err)
	}
	defer pack.Close()
	info, err := pack.Stat()
	if err != nil {
		t.Fatal(err)
	}
	source, err := profile.FromFile(pack, info.Size())
	if err != nil {
		t.Fatal(err)
	}
	apk, err := os.ReadFile(apkPath)
	if err != nil {
		t.Fatal(err)
	}
	patches, err := changes(source, apk)
	if err != nil {
		t.Fatal(err)
	}
	count := 0
	for _, p := range patches {
		if p.offset == control {
			count++
			if !bytes.Equal(p.before, slot.Sector(slot.Blank)) || !bytes.Equal(p.after, slot.Sector(slot.Kept)) {
				t.Fatal("expected the personal image to replace the blank sector with Mali selected")
			}
		}
	}
	if count != 1 {
		t.Fatalf("found %d driver-selection patches, want 1", count)
	}
}

func TestOnlyDeclaredBytesChange(t *testing.T) {
	in := []byte{1, 2, 0, 0, 5, 6, 7, 8}
	edits := []change{{2, nil, []byte{9, 10}}, {5, []byte{6}, []byte{11}}}
	var out bytes.Buffer
	if err := convert(bytes.NewReader(in), &out, 8, edits); err != nil || !bytes.Equal(out.Bytes(), []byte{1, 2, 9, 10, 5, 11, 7, 8}) {
		t.Fatalf("%x %v", out.Bytes(), err)
	}
	for _, broken := range [][]byte{{1, 2, 1, 0, 5, 6, 7, 8}, {1, 2, 0, 0, 5, 4, 7, 8}, in[:7], append(append([]byte{}, in...), 0)} {
		out.Reset()
		if err := convert(bytes.NewReader(broken), &out, 8, edits); err == nil {
			t.Fatal("accepted damaged or incorrect base")
		}
	}
}
