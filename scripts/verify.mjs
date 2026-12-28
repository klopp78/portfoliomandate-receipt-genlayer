// Read-only verification of the controlled, ASCII-only fixture run on Studionet 61999.
import { readFileSync } from 'node:fs'
import { createHash } from 'node:crypto'
import assert from 'node:assert/strict'
import { createClient, abi } from 'genlayer-js'
import { studionet } from 'genlayer-js/chains'

const config = JSON.parse(readFileSync('demo.json', 'utf8'))
const { address, transactions, manager, proposer, mid, pid } = config
assert.notEqual(manager, proposer)
assert.equal(studionet.id, 61999)

const client = createClient({ chain: studionet })
const read = (functionName, ...args) =>
  client.readContract({
    address,
    functionName,
    args,
    transactionHashVariant: 'latest-final',
  })

const sha = (v) => createHash('sha256').update(v).digest('hex')
function pack(v) {
  if (Array.isArray(v)) return '[' + v.map(pack).join(',') + ']'
  if (v && typeof v === 'object') {
    return (
      '{' +
      Object.keys(v)
        .sort()
        .map((k) => JSON.stringify(k) + ':' + pack(v[k]))
        .join(',') +
      '}'
    )
  }
  return JSON.stringify(v)
}
const digest = (v) => sha(pack(v))
const norm = (s) => s.replaceAll('\r\n', '\n').trimEnd()

const code = norm(readFileSync('contracts/portfolio_mandate_receipt.py', 'utf8'))
assert.equal(norm(await client.getContractCode(address)), code)
assert.equal(await read('version'), 'portfoliomandatereceipt.1')
console.log('Matched source', sha(code))

const lines = (name) =>
  readFileSync('examples/' + name + '.txt', 'utf8')
    .trim()
    .split('\n')
const mRaw = readFileSync('examples/mandate.txt', 'utf8')
const pRaw = readFileSync('examples/proposal.txt', 'utf8')
const ph = sha(pRaw)
const rules = lines('mandate').slice(1)
const items = lines('proposal').slice(1)

const actions = [
  ['deploy', manager, []],
  ['create_mandate', manager, ['core-eth-mandate', '-', proposer, JSON.stringify(rules)]],
  ['submit_proposal', proposer, [mid, ph, JSON.stringify(items), 'run-001']],
  ['finalize_receipt', proposer, [pid, ph]],
  ['revoke_mandate', manager, [mid]],
]

assert.equal(transactions.length, actions.length)
for (const [i, [method, actor, args]] of actions.entries()) {
  const tx = await client.waitForTransactionReceipt({
    hash: transactions[i],
    waitUntil: 'finalized',
    fullTransaction: true,
    retries: 5,
    interval: 8000,
  })
  assert.equal(tx.statusName, 'FINALIZED')
  assert.equal(tx.lifecycle.state, 'finalized')
  assert.equal(tx.lifecycle.outcome, 'accepted')
  assert.equal(tx.txExecutionResultName, 'FINISHED_WITH_RETURN')
  assert.equal(BigInt(tx.fees.userValue), 0n)
  assert.equal(tx.from_address.toLowerCase(), actor)
  if (i) {
    assert.equal(tx.to_address.toLowerCase(), address.toLowerCase())
    const call = abi.calldata.decode(Uint8Array.from(tx.data.calldata.raw))
    assert.equal(call.get(''), method)
    assert.deepEqual(call.get('args'), args)
  }
  console.log(method, transactions[i])
}

const mandate = JSON.parse(await read('mandate', mid))
assert.equal(digest(['mandate.v1', mandate]), mid)
assert.deepEqual(mandate, {
  manager,
  label: 'core-eth-mandate',
  parent: '-',
  proposer,
  rules,
  rules_hash: digest(rules),
  time: mandate.time,
})
assert.equal(digest(['proposal.v1', mid, proposer, 'run-001']), pid)
const audit = JSON.parse(await read('audit', pid))
assert.equal(audit.verdict, 'compliant')
assert.equal(audit.comparison.input, digest(audit.bundle))
const rec = JSON.parse(await read('receipt', pid))
assert.deepEqual(rec, {
  proposal: pid,
  audit_hash: digest(audit),
  mandate: mid,
  manager,
  proposer,
  snapshot: ph,
  finalized_at: rec.finalized_at,
})
assert.equal(await read('status', mid), 'revoked')
assert.equal(await read('usable', pid), false)
console.log('Receipt retained, mandate revoked, usability disabled.')
