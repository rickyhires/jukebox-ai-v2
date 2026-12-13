import test from 'node:test'
import assert from 'node:assert/strict'
import {booleanPlan, proposal, parts} from '../src/planning.ts'

const people = [{city:'Toronto', title:'Data Engineer', employer:'Acorn', tags:['SQL','Java','Node.js','Python']}]

test('suggested preferences never add mandatory skills', () => {
 const plan=proposal('Data Engineer in Toronto with SQL and 5+ years. Prefer people who led Python migrations.',people)
 assert.deepEqual(parts(plan),[{city:['Toronto']},{job:{when:'current',titles:['Data Engineer']}},{min_months:60},{tag:'SQL'}])
 assert.equal(plan.preferences[0].strong[0],'led Python migrations')
})

test('keyword-only briefs preserve punctuation and exact terms',()=>{
 assert.deepEqual(parts(proposal('JavaScript or Node.js.',people)),[{tag:'Node.js'}])
 assert.deepEqual(proposal('product research',people),{brief:'product research'})
})

test('Boolean operator precedence and grouping are explicit',()=>{
 assert.deepEqual(booleanPlan('SQL OR Python AND NOT "Data Science"').require,
 {any:[{tag:'SQL'},{all:[{tag:'Python'},{not:{tag:'Data Science'}}]}]})
 assert.deepEqual(booleanPlan('(SQL OR Python) AND Go').require,
 {all:[{any:[{tag:'SQL'},{tag:'Python'}]},{tag:'Go'}]})
})

test('incomplete Boolean expressions require correction',()=>{
 for (const text of ['(Python','Go OR','"SQL','Java JavaScript','()'])assert.throws(()=>booleanPlan(text))
})
