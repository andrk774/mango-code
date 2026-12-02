package ar

import (
 "bytes"
 "fmt"
 "io"
 "testing"
)

func archiveWithSize(size string, body string) []byte {
 return []byte("!<arch>\n"+fmt.Sprintf("%-16s%-12s%-6s%-6s%-8s%-10s`\n", "test.txt/", "0", "0", "0", "100644", size)+body)
}
func TestMangoRejectInvalidSize(t *testing.T) {
 for _, size := range []string{"-1", "-999999999", "invalid", "999999999X"} {
  r := NewReader(bytes.NewReader(archiveWithSize(size,"")))
  if _,err := r.Next(); err==nil { t.Fatalf("accepted invalid size %q",size) }
  // Reader state must not contain a negative count after rejecting the header.
  if _,err := r.Read(make([]byte,1)); err!=io.EOF { t.Fatalf("reader state after rejection: %v",err) }
 }
}
func TestMangoRegularArchive(t *testing.T) {
 r:=NewReader(bytes.NewReader(archiveWithSize("2","ok")))
 h,err:=r.Next();if err!=nil||h.Size!=2 {t.Fatalf("valid header: %v",err)}
 b,err:=io.ReadAll(r);if err!=nil||string(b)!="ok" {t.Fatalf("valid body: %v %q",err,b)}
}
