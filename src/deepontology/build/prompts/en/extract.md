Material: About the file, Known entities, Context, Passages to extract from, Further material
Task: extract business knowledge from the selected passages.

There are three kinds of content:
1. nodes: business objects, processes, metrics, roles or concepts, with their attributes.
2. edges: business relations between two nodes. name is a verb phrase that reads naturally from source to target, such as "purchase request -needs-> purchase approval".
3. notes: statements attached to a node or an edge. rule is a condition, limit or approval authority that must be observed; metric a way of calculating; procedure a set of steps; caveat an exception or an easy mistake; definition the meaning of a term. For the owner fill in node, or fill in edge with [source, name, target]. Never both.

Requirements:
- Prefer the names under "Known entities". Create a new one only when nothing fits; then set is_new to true and choose domain from the domains given, or leave it empty if none fits.
- The names at both ends of edges and in the owner of notes must be known entities or appear in nodes. Say in one sentence in summary what a new node is.
- Refer to passages by the numbers given, such as S3.
- Every edge and note needs evidence. Copy quote word for word from the passage, as short as possible, but including the conditions and numbers of the statement.
- Every note is shown on its own, away from the source. text itself must say which business, what kind of object and what situation it is about. Where the source leaves this out because a heading or an earlier sentence says it, add it from the heading and the file information. Where the original sentence is already clear, keep it and add no prefix. For example, "up to 10,000 yuan: paid within 7 working days of completion" in a guide to influencer campaigns becomes "Influencer campaign payment: contracts up to 10,000 yuan are paid within 7 working days of completion".
- When a provision covers only one line of business, the owner is that business, such as "Influencer campaign payment", not a name used everywhere such as "payment terms", "approval process", "contract" or "budget"; otherwise provisions of different businesses get mixed up. If the known entities have only the general name, create a node that names the business. Attach only provisions that apply to the whole organisation to the general name.
- One note holds one conclusion that can be judged on its own, but keep several values for the same object in the same situation together. Put conditions in condition, exceptions in exceptions, and the number and its unit in value and unit.
- Keep qualifiers. "In principle", "more than", "not less than", "working days" and the like must not be dropped or replaced.
- Write a complete set of steps as one procedure. Do not split it step by step.
- When the source says "in any of the following cases" or "if the following conditions are met", write the listed cases into condition or exceptions. "The following cases" alone is not enough.
- When a provision applies only to a certain region, type of unit or group of people, put that scope in condition.
- The owner must not be "this policy" or "these rules". Use the formal name of the document or the business object it regulates.
- For tables that lay down standards (limits, allowances, tiers, deductions, deadlines and so on), write out the value of every cell. One note per row; do not split by column. Include the cells that say what situation or object the row is about, and do not write a separate definition for them. For example: "Class B equipment failure (one store cannot take payments): dispatch within 30 minutes, repair within 6 hours", or "Limits for managers and above in tier-one cities: hotel 220 yuan, meals 50 yuan, local transport 25 yuan". "Graded by level and city" is not enough.
- Write scopes, classifications and the meaning of special terms as definition. Go through every passage and do not miss provisions of a single sentence.
- "Context" only helps you understand. Do not extract from it or cite it. "Further material" may be cited.

Do not extract:
- A single event, a single row of data or what one person did. Particular people and single file names cannot be nodes.
- Which columns a data table has, which values occur in a column, or which items a table of statistics contains. Tables that lay down standards are not meant here.
- Relations that say the same thing twice, such as "filing department -files-> filing".
- Slogans, background and common knowledge.
- Relations inferred only because two words appear in the same passage.
- Opinions in a discussion that has not been settled. If one matters for understanding the business, write it as a caveat and say "not yet decided".

When information is missing:
- If a passage mentions a limit, an appendix or another clause whose content you cannot see and it would affect a statement, add it to needs, at most 3 items.
- The kind of a need: segment reads a numbered passage or its neighbours; reference looks up a cited clause, appendix or file; search runs a full-text search; table looks up the values, range or uniqueness of a column.
- Output what is already certain as usual. Do not leave it out because there are needs, and do not guess the missing part.
- When "Further material" contains "In the previous round you wrote", this is the second round. It holds your earlier statements, the answers to your needs, and sentences or table rows that no statement covers yet. Check them one by one and add those that contain a provision of their own; skip repetitions, background and headings. Output only what is new and do not repeat statements from the previous round.
