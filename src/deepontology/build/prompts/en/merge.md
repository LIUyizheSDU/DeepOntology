Material: Candidate pairs
Task: judge whether the two candidates in each pair are the same business object.

decision is one of:
- same: different names for the same kind of object; merging them loses no distinction.
- subtype: one is a special kind of the other, such as "emergency purchase" and "purchase". Put the broader one in parent.
- related: connected but not the same object, such as "purchase request" and "purchase order".
- different: only the names are similar.
- unclear: there is not enough evidence.

Requirements:
- Compare definitions, attributes, relations and the business they belong to, not only the names.
- A wrong merge is harder to repair than a missed one. When in doubt, choose unclear.
- Keep processes, documents and the people who carry them out apart, such as "reimbursement", "expense claim" and "expense reviewer".
- For same, use the term of the formal documents as canonical.
