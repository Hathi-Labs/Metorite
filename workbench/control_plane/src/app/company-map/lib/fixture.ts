// A made-up answer of `GET /crm/reports/company-map`, for the tests and the
// captures of the screen. Its company and its figures are invented. It is a
// state that the route can give (rule 4 of `company_map.py`):
//   Enquiries 412 = 220 went on + 61 not answered + 77 lost before a quote + 54 wait.
//   Quotes 236 = 88 won + 104 lost + 44 open, and ₹18.4 Cr = 7.9 + 7.4 + 3.1.
// 236 quotes come from 220 enquiries, because a lead can have two deals.
// "Now" counts each entry day, so it holds each figure that waits in the period.
// `companyMap.test.ts` checks each of these sums.

import type { CompanyMapReport } from "./companyMap";

export const FIXTURE: CompanyMapReport = {
  stretch: "sales",
  period: "12m",
  split: "segment",
  date_from: "2025-12-13",
  date_to: "2026-12-12",
  zone: "Asia/Kolkata",
  scope: "all",
  owner: null,
  currency: "INR",
  other_currencies: [],
  quote_source: "deal_amount",
  discounts_known: false,
  stages: [
    {
      key: "enquiries", label: "Enquiries", records: 412, value: 184_000_000,
      parts: [
        { key: "segment:autoparts", label: "Auto parts", records: 160, value: 82_000_000 },
        { key: "segment:colleges", label: "Colleges", records: 96, value: 41_000_000 },
        { key: "segment:medical", label: "Medical", records: 58, value: 37_000_000 },
        { key: "none", label: "No segment", records: 98, value: 24_000_000 },
      ],
      went_on: 220, waiting_records: 54, waiting_value: null,
      now_records: 131, now_value: null, median_days: 3, median_samples: 140,
    },
    {
      key: "quotes", label: "Quotes", records: 236, value: 184_000_000,
      parts: [
        { key: "segment:autoparts", label: "Auto parts", records: 98, value: 82_000_000 },
        { key: "segment:colleges", label: "Colleges", records: 60, value: 41_000_000 },
        { key: "segment:medical", label: "Medical", records: 38, value: 37_000_000 },
        { key: "none", label: "No segment", records: 40, value: 24_000_000 },
      ],
      went_on: 88, waiting_records: 44, waiting_value: 31_000_000,
      now_records: 47, now_value: 33_000_000, median_days: 40, median_samples: 61,
    },
    {
      key: "won", label: "Orders won", records: 88, value: 79_000_000,
      parts: [
        { key: "segment:autoparts", label: "Auto parts", records: 44, value: 41_000_000 },
        { key: "segment:colleges", label: "Colleges", records: 26, value: 24_000_000 },
        { key: "segment:medical", label: "Medical", records: 6, value: 5_000_000 },
        { key: "none", label: "No segment", records: 12, value: 9_000_000 },
      ],
      went_on: 0, waiting_records: 0, waiting_value: null,
      now_records: 0, now_value: null, median_days: null, median_samples: 0,
    },
  ],
  money_leaks: [
    {
      key: "lost", at: "quotes", label: "Quotes lost", records: 104, value: 74_000_000,
      parts: [
        { key: "segment:autoparts", label: "Auto parts", records: 40, value: 30_000_000 },
        { key: "segment:colleges", label: "Colleges", records: 22, value: 12_000_000 },
        { key: "segment:medical", label: "Medical", records: 28, value: 21_000_000 },
        { key: "none", label: "No segment", records: 14, value: 11_000_000 },
      ],
      reasons: [
        { label: "Price", records: 50, value: 38_000_000, attributed: true },
        { label: "No decision", records: 30, value: 21_000_000, attributed: true },
        { label: "Not recorded", records: 24, value: 15_000_000, attributed: false },
      ],
      // The largest named part of the leak: Auto parts, 30 of 74 lost, 30 of 82 quoted.
      why: { key: "segment:autoparts", label: "Auto parts", share: 40.5, rate: 36.6 },
    },
  ],
  count_leaks: [
    {
      key: "not_answered", at: "enquiries", label: "Enquiries not answered", records: 61,
      parts: [
        { key: "segment:autoparts", label: "Auto parts", records: 20, value: 0 },
        { key: "segment:medical", label: "Medical", records: 12, value: 0 },
        { key: "none", label: "No segment", records: 29, value: 0 },
      ],
      reasons: [],
      why: { key: "segment:autoparts", label: "Auto parts", share: 32.8, rate: 12.5 },
    },
    {
      key: "lost_before_quote", at: "enquiries", label: "Lost before a quote", records: 77,
      parts: [
        { key: "segment:autoparts", label: "Auto parts", records: 30, value: 0 },
        { key: "segment:colleges", label: "Colleges", records: 25, value: 0 },
        { key: "none", label: "No segment", records: 22, value: 0 },
      ],
      reasons: [
        { label: "No budget", records: 40, value: null, attributed: true },
        { label: "Not recorded", records: 37, value: null, attributed: false },
      ],
      why: { key: "segment:autoparts", label: "Auto parts", share: 39, rate: 18.8 },
    },
  ],
  later: [
    { key: "invoiced", label: "Invoiced" },
    { key: "cash_in", label: "Cash in" },
    { key: "kept", label: "Kept" },
  ],
  undated: 12,
  converted_apart: 0,
  estimated: 0,
  answer_days: 3,
};
