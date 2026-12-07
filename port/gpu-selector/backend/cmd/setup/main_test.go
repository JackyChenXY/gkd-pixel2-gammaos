// SPDX-License-Identifier: Apache-2.0
package main

import (
	"crypto/sha256"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"pixel2/gpu/card"
)

func TestOutputCanCoexistWithPreviousRelease(t *testing.T) {
	dir := t.TempDir()
	old := filepath.Join(dir, "GKD-Pixel2-GammaOS-AT4K-Mali.img")
	if err := os.WriteFile(old, []byte("previous release"), 0600); err != nil {
		t.Fatal(err)
	}
	path := filepath.Join(dir, card.PersonalName)
	newImage := []byte("current release")
	digest := fmt.Sprintf("%x", sha256.Sum256(newImage))
	if ok, err := reusable(path, int64(len(newImage)), digest); ok || err != nil {
		t.Fatalf("previous release blocks new output: %t %v", ok, err)
	}
	if err := os.WriteFile(path, newImage, 0600); err != nil {
		t.Fatal(err)
	}
	if ok, err := reusable(path, int64(len(newImage)), digest); !ok || err != nil {
		t.Fatalf("current release cache not recognized: %t %v", ok, err)
	}
	if ok, err := reusable(path, int64(len(newImage)), "incorrect hash"); ok || err == nil {
		t.Fatal("accepted a mismatched cache")
	}
}

func TestLocalImagerEntry(t *testing.T) {
	dir := t.TempDir()
	if external := os.Getenv("PIXEL2_TEST_MANIFEST_DIR"); external != "" {
		dir = external
	}
	path := filepath.Join(dir, "测试 #1.img")
	f, err := manifest(path, card.Current())
	if err != nil {
		t.Fatal(err)
	}
	b, err := os.ReadFile(f)
	if err != nil {
		t.Fatal(err)
	}
	var m struct {
		OS []map[string]any `json:"os_list"`
	}
	if err = json.Unmarshal(b, &m); err != nil || len(m.OS) != 1 {
		t.Fatal("invalid manifest", err)
	}
	entry := m.OS[0]
	s, _ := entry["url"].(string)
	if !strings.HasPrefix(s, "file:///") || !strings.Contains(s, "%23") || !strings.Contains(s, "%E6%B5%8B") || entry["icon"] == nil || entry["release_date"] == nil || entry["extract_sha256"] != card.Current().MaliSHA256 {
		t.Fatal(entry)
	}
}
