package jose

import (
 "crypto/rand"
 "crypto/rsa"
 "encoding/base64"
 "encoding/json"
 "testing"
 "time"
)

func TestMangoRSAInputBounds(t *testing.T) {
 enormous:=base64.RawURLEncoding.EncodeToString(append([]byte{1},make([]byte,8192)...))
 cases:=[]map[string]string{
  {"kty":"RSA","n":enormous,"e":"AQAB"},
  {"kty":"RSA","n":enormous,"e":"AQAB","d":"AQ","p":"Aw","q":"BQ"},
  {"kty":"RSA","n":"Dw","e":"AQAB","d":"AQ","p":enormous,"q":"BQ"},
  {"kty":"RSA","n":"EQ","e":"AQAB","d":"AQ","p":"Aw","q":"BQ"},
 }
 for _,v:=range cases {data,_:=json.Marshal(v);started:=time.Now();var key JSONWebKey
  if err:=json.Unmarshal(data,&key);err==nil {t.Fatal("accepted malformed RSA input")}
  if time.Since(started)>time.Second {t.Fatal("RSA rejection unexpectedly slow")}
 }
}
func TestMangoValidRSACompatibility(t *testing.T) {
 key,err:=rsa.GenerateKey(rand.Reader,2048);if err!=nil {t.Fatal(err)}
 for _,value:=range []interface{}{key,&key.PublicKey} {
  data,err:=json.Marshal(JSONWebKey{Key:value});if err!=nil {t.Fatal(err)}
  var decoded JSONWebKey;if err:=json.Unmarshal(data,&decoded);err!=nil {t.Fatal(err)}
  if !decoded.Valid() {t.Fatal("roundtrip invalid")}
 }
}
