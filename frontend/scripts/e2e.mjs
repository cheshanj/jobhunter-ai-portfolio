import { spawn } from 'node:child_process'
import http from 'node:http'
import { fileURLToPath } from 'node:url'
import path from 'node:path'

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const viteBin = path.join(root, 'node_modules', 'vite', 'bin', 'vite.js')
const playwrightBin = path.join(root, 'node_modules', '@playwright', 'test', 'cli.js')
const url = 'http://127.0.0.1:5173'

function assertNoExistingServer() {
  return new Promise((resolve, reject) => {
    const req = http.get(url, res => {
      res.resume()
      reject(new Error(`${url} is already in use; refusing to run E2E tests against a non-isolated server.`))
    })
    req.on('error', () => resolve())
    req.setTimeout(500, () => {
      req.destroy()
      resolve()
    })
  })
}

function waitForServer(serverProcess, deadlineMs = 60_000) {
  const started = Date.now()
  return new Promise((resolve, reject) => {
    let settled = false
    const finish = callback => value => {
      if (settled) return
      settled = true
      serverProcess.off('exit', handleExit)
      callback(value)
    }
    const succeed = finish(resolve)
    const fail = finish(reject)
    const handleExit = code => fail(new Error(`Vite exited before ${url} was ready (exit code ${code ?? 1}).`))
    serverProcess.once('exit', handleExit)
    const check = () => {
      const req = http.get(url, res => {
        res.resume()
        succeed()
      })
      req.on('error', () => {
        if (Date.now() - started > deadlineMs) {
          fail(new Error(`Timed out waiting for ${url}`))
        } else {
          setTimeout(check, 500)
        }
      })
      req.setTimeout(1000, () => {
        req.destroy()
      })
    }
    check()
  })
}

function run(command, args, options = {}) {
  return new Promise(resolve => {
    const child = spawn(command, args, {
      cwd: root,
      stdio: 'inherit',
      shell: false,
      ...options,
    })
    child.on('exit', code => resolve(code ?? 1))
  })
}

await assertNoExistingServer()

const buildExitCode = await run(process.execPath, [viteBin, 'build', '--clearScreen', 'false'])
if (buildExitCode !== 0) {
  throw new Error(`Vite production build failed (exit code ${buildExitCode}).`)
}

const vite = spawn(process.execPath, [viteBin, 'preview', '--host', '127.0.0.1', '--port', '5173', '--strictPort', '--clearScreen', 'false'], {
  cwd: root,
  stdio: 'inherit',
  shell: false,
})

let exitCode = 1
try {
  await waitForServer(vite)
  exitCode = await run(process.execPath, [playwrightBin, 'test', ...process.argv.slice(2)], {
    env: { ...process.env, PLAYWRIGHT_EXTERNAL_SERVER: '1' },
  })
} finally {
  vite.kill()
}

process.exit(exitCode)
