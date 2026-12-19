import assert from 'node:assert/strict'
import test from 'node:test'
import { webDestination, monitoringConnections } from '../frontend/src/config/platform.ts'

test('navigation allows HTTP(S) but rejects scripts, streams and embedded credentials', () => {
  assert.equal(webDestination('http://172.16.1.8/login'), 'http://172.16.1.8/login')
  for (const value of ['javascript:alert(1)', 'data:text/html,test', 'rtsp://camera/stream', '//camera/login', 'https://admin:secret@camera/', null]) assert.equal(webDestination(value), '')
})
test('monitoring login defaults to the site and supports a separate login page', () => {
  assert.deepEqual(monitoringConnections({ monitoring: [{ name: '车间监控', url: 'https://camera.example/view' }] }), [{ name: '车间监控', url: 'https://camera.example/view', loginUrl: 'https://camera.example/view' }])
  const result = monitoringConnections({ monitoring: [{ name: '录像机', url: 'https://camera.example/', loginUrl: 'https://camera.example/login' }] })
  assert.equal(result[0].loginUrl, 'https://camera.example/login')
})
test('unconfigured or malformed entries never become actionable links', () => {
  for (const input of [null, {}, { monitoring: null }, { monitoring: [{ name: 'bad', url: 'javascript:alert(1)' }] }, { monitoring: [{ name: 'bad', url: 'https://camera.example/', loginUrl: 'javascript:alert(1)' }] }]) assert.deepEqual(monitoringConnections(input), [])
})
