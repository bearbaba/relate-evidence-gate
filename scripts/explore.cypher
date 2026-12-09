// Explore an EvidenceGraph Gate store in Relate.
//
// Option A (CLI):   relate query -d out/evidence-gate.rl < scripts/explore.cypher
// Option B (serve): relate serve --database out/evidence-gate.rl --http 7474 --bolt 7687 --mcp 7475 --auth judge:judgepass
//                   then open Neo4j Browser against bolt://localhost:7687
//                   and paste any query below.

// 1. The whole case graph at a glance
MATCH (n) RETURN labels(n)[0] AS label, count(n) AS nodes ORDER BY label;

// 2. Every decision with its reasons
MATCH (p:PaymentRequest)-[:DECIDED_AS]->(d:Decision)
RETURN p.id AS request, d.outcome AS outcome, d.reasons AS reasons
ORDER BY request;

// 3. Why was req-review-002 sent to REVIEW? (support vs contradiction)
MATCH (s:Evidence)-[:SUPPORTS]->(cl:Claim)<-[:CONTRADICTS]-(x:Evidence)
RETURN cl.id AS claim, s.evidence_id AS supporting, x.evidence_id AS contradicting;

// 4. The duplicate evidence_id that blocked req-block-003
MATCH (e:Evidence)
WITH e.evidence_id AS eid, collect(DISTINCT e.content_hash) AS hashes, count(e) AS submissions
WHERE submissions > 1
RETURN eid, hashes, submissions, size(hashes) > 1 AS conflicting;

// 5. Citation chains (who relies on whom)
MATCH path = (e:Evidence)-[:CITES*1..8]->(t:Evidence)
RETURN [n IN nodes(path) | n.evidence_id] AS chain, length(path) AS depth
ORDER BY depth DESC;

// 6. Independent roots per request (echo-chamber detector)
MATCH (p:PaymentRequest)-[:ASSERTS]->(cl:Claim)<-[:SUPPORTS]-(e:Evidence)
WHERE NOT EXISTS { MATCH (e)-[:CITES]->(o:Evidence)-[:SUPPORTS]->(cl) }
RETURN p.id AS request, count(DISTINCT e.evidence_id) AS independent_roots
ORDER BY request;

// 7. Full audit trail for one request: agent -> request -> decision -> evidence
MATCH (a:Agent)-[:SUBMITTED]->(p:PaymentRequest {id: 'req-allow-001'})
      -[:DECIDED_AS]->(d:Decision)-[:BASED_ON]->(e:Evidence)
RETURN a.id AS agent, d.outcome AS outcome, collect(e.evidence_id) AS based_on;
