import test from "node:test";
import assert from "node:assert/strict";
import { scenarios, fixtureFor } from "./fixtures.js";
import { inspectFixture, createReport, compareExpected, stableStringify } from "./model.js";

for (const scenario of scenarios) {
  test(`scenario contract: ${scenario.id}`, async () => {
    const report = await createReport(fixtureFor(scenario.id));
    for (const check of compareExpected(report, scenario.expected)) {
      assert.equal(check.actual, check.expected, check.field);
    }
    assert.equal(report.measureCalculation, "not-evaluated");
    assert.equal(report.simulation, true);
  });
}

test("the newest invalid candidate is not replaced with an older valid candidate", () => {
  assert.equal(inspectFixture(fixtureFor("newest-invalid")).selected.id, "toc-0042");
});
test("terminology outage blocks conformance pass without inventing a data error", () => {
  const report = inspectFixture(fixtureFor("terminology-offline"));
  assert.equal(report.counts.error, 0);
  assert.equal(report.stages[3].state, "incomplete");
  assert.equal(report.conformance, "indeterminate");
});
test("identity conflict is an integrity failure, separate from simulated structural conformance", () => {
  const report = inspectFixture(fixtureFor("identity-conflict"));
  assert.equal(report.integrity, "fail");
  assert.equal(report.conformance, "pass");
  assert.equal(report.readiness, "indeterminate");
});
test("replay is deterministic and does not mutate captured input", async () => {
  const fixture = fixtureFor("newest-invalid");
  const before = structuredClone(fixture);
  assert.deepEqual(await createReport(fixture), await createReport(structuredClone(fixture)));
  assert.deepEqual(fixture, before);
});
test("hashes change when evidence or baseline changes", async () => {
  const fixture = fixtureFor("valid");
  const original = await createReport(fixture);
  fixture.bundle.entry[6].resource.valueQuantity.value = 80;
  const changed = await createReport(fixture);
  assert.notEqual(changed.manifest.inputSha256, original.manifest.inputSha256);
  assert.equal(changed.manifest.configSha256, original.manifest.configSha256);
  fixture.baseline.rulePack = "demo-readiness/0.2.0";
  assert.notEqual((await createReport(fixture)).manifest.configSha256, original.manifest.configSha256);
});
test("object key order does not change substantive comparison", () => {
  assert.equal(stableStringify({ a: 1, b: { c: 2, d: 3 } }), stableStringify({ b: { d: 3, c: 2 }, a: 1 }));
});
test("ambiguous attachments stop dependent stages", () => {
  const report = inspectFixture(fixtureFor("ambiguous-attachment"));
  assert.equal(report.stages[1].state, "failed");
  assert.equal(report.stages[2].state, "not-run");
  assert.equal(report.stages[3].state, "not-run");
});
test("a simulated timeout is an execution failure rather than failed conformance", () => {
  const report = inspectFixture(fixtureFor("validator-timeout"));
  assert.equal(report.conformance, "indeterminate");
  assert.equal(report.findings[0].source, "Execution");
});
test("no-candidate result does not select any document or claim a pass", () => {
  const report = inspectFixture(fixtureFor("no-candidate"));
  assert.equal(report.selected, null);
  assert.equal(report.outcome, "no-candidate");
  assert.equal(report.conformance, "indeterminate");
});
test("unknown scenarios fail explicitly", () => {
  assert.throws(() => fixtureFor("unsupported"), /Unknown scenario/);
});
