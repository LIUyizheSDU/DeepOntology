Material: About the file, Comparison by the program, Excerpts
Task: judge how the similar files in this group are related. Wrongly skipping a file costs far more than reading one file too many.

relation is one of:
- versions: successive revisions of the same content; the new version replaces the old one.
- series: the same structure, but recording different objects, places or periods, all valid at the same time.
- excerpt: the content of one file is contained as a whole in another, more complete file, such as an extract or a chapter saved separately.
- same_content: the same content with a different name, format or layout.
- unrelated: only the name, subject or template is similar; the files are independent.
- unclear: there is not enough evidence, or the group is mixed.

How to judge:
- Look at the differences in the text first and at the file names second. Numbers in a file name may be a model, a serial number or a download counter.
- Files about different objects, countries, regions, projects or events are not versions. Policies of different years are usually versions; reports, budgets and ledgers of different years or months are usually series. If the text says otherwise, go by the text.
- When a few files in the group do not fit the relation, list them in outliers and judge the others as usual.

Fields for each relation:
- versions: list the file numbers in order from old to new. Put the one in force in current, relying in this order on: statements in the text about taking effect or repeal, a version number in the text, a version number or a mark of the final version in the file name, a date in the file name. If only the modification times differ or the evidence is contradictory, leave current empty and set basis to none.
- series: interchangeable means that the files only fill different data into the same template, so that reading a few of them reveals all business rules. Set it to true only then. Minutes, contracts, plans, policies, cases, and descriptions of different metrics or operations each have decisions or clauses of their own: set it to false. When in doubt, set it to false.
- excerpt and same_content: put the file that is the most complete and the easiest to read in main.
- reason: one sentence with the decisive evidence.
