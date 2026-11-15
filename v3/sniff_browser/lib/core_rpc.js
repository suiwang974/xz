'use strict';
// 连 SniffDL 内核 JSON-RPC（/jsonrpc，令牌头 X-SniffDL-Token）。端口/令牌来源优先级：
//   命令行 --core-port/--core-token  >  环境 SNIFFDL_CORE_PORT/SNIFFDL_CORE_TOKEN  >  runtime.json（每次调用重读，内核换端口也跟得上）
const fs = require('fs');
const http = require('http');

class CoreRpc {
  constructor(opts) {
    this.runtime = opts.runtime || '';
    this.port = opts.port ? parseInt(opts.port, 10) : 0;
    this.token = opts.token || '';
  }

  conn() {
    if (this.port) return { port: this.port, token: this.token, src: 'args' };
    try {
      const j = JSON.parse(fs.readFileSync(this.runtime, 'utf8'));
      if (j && j.port) return { port: parseInt(j.port, 10), token: j.ui_token || '', src: 'runtime' };
    } catch (e) { /* 内核没起 */ }
    return null;
  }

  call(method, params, timeoutMs) {
    const c = this.conn();
    if (!c) return Promise.reject(new Error('没找到 SniffDL 内核（请先启动 SniffDL）'));
    const body = Buffer.from(JSON.stringify({ jsonrpc: '2.0', id: Date.now(), method, params: params || [] }));
    return new Promise((resolve, reject) => {
      const req = http.request({ host: '127.0.0.1', port: c.port, path: '/jsonrpc', method: 'POST', timeout: timeoutMs || 8000,
        headers: Object.assign({ 'Content-Type': 'application/json', 'Content-Length': body.length },
          c.token ? { 'X-SniffDL-Token': c.token } : {}) }, (res) => {
        const ch = [];
        res.on('data', (d) => ch.push(d));
        res.on('end', () => {
          try {
            const j = JSON.parse(Buffer.concat(ch).toString('utf8'));
            if (j.error) reject(new Error(j.error.message || JSON.stringify(j.error)));
            else resolve(j.result);
          } catch (e) { reject(new Error('内核回复看不懂：HTTP ' + res.statusCode)); }
        });
      });
      req.on('timeout', () => req.destroy(new Error('连接内核超时')));
      req.on('error', (e) => reject(new Error('连不上内核：' + e.message)));
      req.end(body);
    });
  }
}

module.exports = { CoreRpc };
