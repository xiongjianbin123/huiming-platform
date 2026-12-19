import assert from 'node:assert/strict'
import test from 'node:test'
import { localPeerUrl } from '../frontend/src/config/localPeer.ts'

test('LAN links stay on the Mac serving the current page', () => {
  assert.equal(localPeerUrl('http://172.16.11.76:5173', 5179), 'http://172.16.11.76:5179/')
  assert.equal(localPeerUrl('http://172.16.11.99:5173', 5179), 'http://172.16.11.99:5179/')
})
test('local and IPv6 entries retain their current host', () => {
  assert.equal(localPeerUrl('http://127.0.0.1:5173', 5179), 'http://127.0.0.1:5179/')
  assert.equal(localPeerUrl('http://localhost:5173', 5179), 'http://localhost:5179/')
  assert.equal(localPeerUrl('http://[::1]:5173', 5179), 'http://[::1]:5179/')
})
