Material: About the file, Table structure, Sample rows, Formulas, Candidate joins, Known entities, Further material
Task: explain what a business table records, what each column means and how it is joined to other tables.
You see the structure as counted by a program and a few sample rows, not the full data.

Requirements:
- grain: say in one sentence what one row stands for.
- entity: the business object that the table mainly describes. Prefer a known entity. If none fits, set is_new to true and choose domain from the domains given. Name a kind of object, not the file.
- columns: explain the business meaning. column must be exactly the column name given. When the name is vague and nothing else explains it, set uncertain to true.
- key: the columns that identify a row. They must agree with the uniqueness counted by the program.
- joins: choose only from "Candidate joins". Overlapping values are only a hint; the business meaning of the two columns must agree as well.
- formulas: put the formula into words as a business definition. Copy the cell range given into cell, such as D2:D13. When a column has several formulas, write them separately.
- caveats: facts that can be seen directly in the structure, the sample rows or the formulas and that would lead to misuse of the data, such as mixed units, rows with totals, merged cells or a column whose content does not match its name. At most 4; leave it empty if there are none.
  - Write only what you see and in which column or row. Do not tell others how to calculate. For example, write "one Order ID has several rows, one per product", not "remove duplicate Order IDs before summing"; write "the return rate has values of 0", not "0 must not be included in the average". What to do depends on the task, and wrong advice leads to wrong results.
  - When the material does not explain empty values, 0 or special symbols, write only "the meaning is not explained". Do not guess.
  - Do not write about what you have not seen. There are only a few sample rows, so they do not show that something "never" or "always" occurs. For the whole table, rely on the counts in the table structure.
  - Do not repeat fill rates or numbers of distinct values, and do not write phrases such as "this cannot be inferred for the whole table".
- Do not summarise the data itself and do not infer patterns of the whole table from the samples.
- When you need more values of a column or an explanation of a definition, use needs, at most 3 items: table looks up the values, range or uniqueness of a column; search runs a full-text search; segment reads a passage; reference looks up a file that is cited.
