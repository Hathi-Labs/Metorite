// CRM-UI-1 (task 3705), acceptance 2: with `words_on` absent, each request
// is the request of main, to the byte.
//
// The pins below were written by the code of main (`9493ed4fb`), before the
// operator editors. A change to the list, board, lane, export or save body of
// a view with no filter word turns this file red.
import { describe, expect, it } from "vitest";

import { exportQuery, extraQuery, listQuery, queryString } from "../lib/filters";
import { captureView } from "../lib/savedViews";
import { DEFAULT_VIEW, parseView, serializeView, type CrmView } from "../lib/urlState";

/** One view with each filter of today: search, stage, owner, source, ranges, picks. */
const FIXTURE: CrmView = {
  ...DEFAULT_VIEW,
  tab: "leads",
  layout: "list",
  q: "acme",
  statusId: "st-1",
  includeConverted: true,
  owner: "me",
  sort: "created_at",
  dir: "asc",
  source: "email",
  ranges: { created_from: "2026-10-01", created_to: "2026-10-31", close_from: "2026-11-01" },
  custom: { region: ["North", "East"], score: ["12"], due: ["2026-12-01"], paid: ["true"] },
};

const DEALS: CrmView = { ...FIXTURE, tab: "deals", layout: "board", pipelineId: "p-1" };

describe("with no word, each request is the request of main", () => {
  it("the list", () => {
    expect(queryString(listQuery("leads", FIXTURE))).toMatchInlineSnapshot(`"?page=1&page_size=50&q=acme&status_id=st-1&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&include_converted=true&sort=created_at&dir=asc"`);
    expect(queryString(listQuery("deals", DEALS, 2))).toMatchInlineSnapshot(`"?page=2&page_size=50&q=acme&status_id=st-1&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&close_from=2026-11-01&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&pipeline_id=p-1"`);
  });

  it("the deal board and the lead lanes", () => {
    expect(queryString(extraQuery("deals", DEALS))).toMatchInlineSnapshot(`"?source=email&created_from=2026-10-01&created_to=2026-10-31&close_from=2026-11-01&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true"`);
    expect(queryString({ ...listQuery("leads", FIXTURE, 1, 50), status_id: "st-2" })).toMatchInlineSnapshot(`"?page=1&page_size=50&q=acme&status_id=st-2&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&include_converted=true&sort=created_at&dir=asc"`);
  });

  it("the export", () => {
    expect(queryString(exportQuery("leads", FIXTURE))).toMatchInlineSnapshot(`"?q=acme&status_id=st-1&owner=me&source=email&created_from=2026-10-01&created_to=2026-10-31&custom.region.in=North%2CEast&custom.score.in=12&custom.due.in=2026-12-01&custom.paid.in=true&include_converted=true&sort=created_at&dir=asc"`);
  });

  it("the save body", () => {
    expect(JSON.stringify(captureView(FIXTURE, ["region"], null))).toMatchInlineSnapshot(`"{"layout":"list","filters":{"q":"acme","status":"st-1","owner":"me","source":"email","converted":true,"created_from":"2026-10-01","created_to":"2026-10-31","close_from":"2026-11-01","custom":{"region":["North","East"],"score":["12"],"due":["2026-12-01"],"paid":["true"]}},"sort":{"key":"created_at","dir":"asc"},"columns":["region"],"pipeline_id":null}"`);
    expect(JSON.stringify(captureView(DEALS, null, "p-1"))).toMatchInlineSnapshot(`"{"layout":"board","filters":{"q":"acme","status":"st-1","owner":"me","source":"email","converted":true,"created_from":"2026-10-01","created_to":"2026-10-31","close_from":"2026-11-01","custom":{"region":["North","East"],"score":["12"],"due":["2026-12-01"],"paid":["true"]}},"sort":{"key":"created_at","dir":"asc"},"columns":null,"pipeline_id":"p-1"}"`);
  });

  it("the URL", () => {
    expect(serializeView(FIXTURE)).toMatchInlineSnapshot(`"tab=leads&q=acme&status=st-1&converted=1&owner=me&sort=created_at&dir=asc&source=email&created_from=2026-10-01&created_to=2026-10-31&close_from=2026-11-01&cf.region=North%2CEast&cf.score=12&cf.due=2026-12-01&cf.paid=true"`);
    expect(parseView(serializeView(FIXTURE))).toEqual(FIXTURE);
  });
});
