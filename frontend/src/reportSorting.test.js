import test from 'node:test';
import assert from 'node:assert/strict';
import {sortReports} from './reportSorting.js';

const reports=[
 {id:27,report_date:'2026-12-22',created_at:'2026-12-22T10:00:00Z',updated_at:'2026-12-22T10:00:00Z'},
 {id:28,report_date:'2026-12-23',created_at:'2026-12-23T09:00:00Z',updated_at:'2026-12-23T09:00:00Z'},
 {id:29,report_date:'2026-12-23',created_at:'2026-12-23T10:00:00Z',updated_at:'2026-12-23T11:00:00Z'},
];

test('newest sorts by report date, then most recently created report',()=>{
 assert.deepEqual(sortReports(reports,'newest').map(r=>r.id),[29,28,27]);
});
test('oldest sorts by report date, then earliest creation on the same date',()=>{
 assert.deepEqual(sortReports(reports,'oldest').map(r=>r.id),[27,28,29]);
});
test('last updated sorts by modification timestamp',()=>{
 assert.deepEqual(sortReports(reports,'updated').map(r=>r.id),[29,28,27]);
});
test('sorting does not mutate the source array',()=>{
 const original=reports.map(r=>r.id);sortReports(reports,'newest');assert.deepEqual(reports.map(r=>r.id),original);
});
