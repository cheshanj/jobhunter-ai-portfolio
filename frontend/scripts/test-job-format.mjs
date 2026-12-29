import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import vm from 'node:vm'
import ts from 'typescript'

const sourcePath = path.resolve('src/utils/jobFormat.ts')
const source = fs.readFileSync(sourcePath, 'utf8')
const js = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
}).outputText

const sandbox = { exports: {}, module: { exports: {} } }
vm.runInNewContext(js, sandbox, { filename: sourcePath })
const { formatDescription } = sandbox.exports

const inlineSections = formatDescription(
  'Job Description Responsibilities: Coordinate office records - Manage calendars - Prepare reports Qualifications: 2 years office experience Benefits: Dental and paid vacation'
)

const inlineSummary = inlineSections
  .map(block => block.type === 'heading' ? `h:${block.text}` : `${block.type}:${block.text}`)
  .slice(0, 8)

assert.equal(JSON.stringify(inlineSummary), JSON.stringify([
  'h:Responsibilities',
  'paragraph:Coordinate office records',
  'bullet:Manage calendars',
  'bullet:Prepare reports',
  'h:Qualifications',
  'paragraph:2 years office experience',
  'h:Benefits',
  'paragraph:Dental and paid vacation',
]))

const escaped = formatDescription('Overview\\nThis role supports operations.<br>Requirements: Strong Excel skills')
assert.equal(escaped[0].type, 'heading')
assert.equal(escaped[0].text, 'Overview')
assert.equal(escaped.at(-2).type, 'heading')
assert.equal(escaped.at(-2).text, 'Requirements')

console.log('jobFormat smoke passed')
