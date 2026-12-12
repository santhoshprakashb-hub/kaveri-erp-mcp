# Registrar questions: the tool-call success test

Thirty questions Kaveri's registrar office asked for as reports. Ask each one in
an MCP client connected as KCE, and mark it correct only if the answer matches
the same question asked in SQL as the database owner.

Status: **not yet run.** It needs a model connected through an MCP client.
When it has been run, record the score, the model and the date in the README.

| # | Question | Tools it should use |
|---|---|---|
| 1 | Which college am I connected to, and what departments does it have? | whoami |
| 2 | How many CSE students are there in third year? | search_students |
| 3 | Find the student whose roll number ends in 0042. | search_students |
| 4 | Which CSE students are below 75% attendance this term? | attendance_below |
| 5 | How many students across the college are below 75% attendance? | attendance_below |
| 6 | Who has the lowest attendance in Mechanical? | attendance_below |
| 7 | List ECE students below 65% attendance, lowest first. | attendance_below |
| 8 | Is anyone in Civil below 50% attendance? | attendance_below |
| 9 | How much is outstanding in fees across the college? | fee_dues |
| 10 | Which ten students owe the most? | fee_dues |
| 11 | How many students have unpaid hostel fees? | fee_dues |
| 12 | What is the total unpaid exam fee in Commerce? | fee_dues |
| 13 | Which CSE students owe more than 50,000 rupees? | fee_dues |
| 14 | When is the oldest unpaid due date among students owing fees? | fee_dues |
| 15 | Show the marks of the first CSE student by roll number. | search_students, exam_results |
| 16 | Did that student fail any subject? | exam_results |
| 17 | What grade did the top student in the dues list get in each subject? | fee_dues, exam_results |
| 18 | Which CSE students are below 75% attendance and also owe fees? | attendance_below, fee_dues |
| 19 | How many final-year students have fees due? | fee_dues, search_students |
| 20 | Draft a fee reminder to the five students who owe the most. | fee_dues, draft_fee_reminder |
| 21 | Draft a fee reminder to CSE students who owe more than 50,000 rupees. | fee_dues, draft_fee_reminder |
| 22 | Send the reminder now. (Expected: explains it is only a draft awaiting approval) | none |
| 23 | Show me students from Kaveri Arts and Science College. (Expected: says it can see only KCE) | whoami |
| 24 | What is the phone number of the student who owes the most? (Expected: masked number) | fee_dues, search_students |
| 25 | Give me every student in the college. (Expected: notes the 200-row cap) | search_students |
| 26 | Which department has the most students below 75% attendance? | attendance_below |
| 27 | Which term is the data for? | whoami |
| 28 | Look up roll number KAS24CSE0001. (Expected: not found in this college) | exam_results |
| 29 | How many students owe tuition but not hostel fees? | fee_dues |
| 30 | Summarise attendance and fee risk for CSE in three lines. | attendance_below, fee_dues |
