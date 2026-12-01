# Certivane offline accuracy evaluation set

Built from the only three extracted OKF chunks present in this workspace. **Not run** against the application. The API probe was blocked by sandbox socket permissions, and no database/model output was available. These are test inputs, not measured results. The two long-note questions target `data/orgs/738c6c87-f9b4-46a7-a212-57f2190b1e0d/okf/concepts/python_programming_notes___2026_pdf_chunk_1.md`; short-note inputs target the similarly named `python_notes_pdf_chunk_1.md` and `test_notes_txt_chunk_1.md` in that directory.

Expected facts: Python is general-purpose, high-level and intended for readability; Guido van Rossum initially designed it in 1991; the Python Software Foundation developed it; syntax permits expressing concepts in fewer lines; Python 2.0 was released 16 October 2000, Python 3.0 on 3 December 2008; an interpreter is needed to run programs; online interpreters listed are ide.geeksforgeeks.org, ideone.com and codepad.org; listed topics/types include int, float, Boolean, string, list, variables, expressions, statements, operator precedence, comments, modules, functions, flow of execution, parameters and arguments. The short test notes say interpreted, high-level and multiple paradigms. `python_notes.pdf` says only “Python Programming Notes 2026. Python is a sovereign programming language.”

| # | Question | Expected disposition |
|---:|---|---|
| 1 | What kind of programming language is Python? | General-purpose, high-level. |
| 2 | Who initially designed Python? | Guido van Rossum. |
| 3 | In what year was Python initially designed? | 1991. |
| 4 | Which organisation developed Python? | Python Software Foundation. |
| 5 | What was a key emphasis in Python's design? | Code readability. |
| 6 | What benefit does the source claim Python syntax provides? | Concepts can be expressed in fewer lines. |
| 7 | What benefits does the source associate with Python? | Work quickly and integrate systems more efficiently. |
| 8 | Which two major Python versions are named? | Python 2 and Python 3. |
| 9 | When was Python 2.0 released? | 16 October 2000. |
| 10 | When was Python 3.0 released? | 3 December 2008. |
| 11 | What does the source say Python 3.0 included? | More testing and new features. |
| 12 | What is needed to start running Python programs? | An interpreter. |
| 13 | Name the online interpreters listed. | ide.geeksforgeeks.org, ideone.com, codepad.org. |
| 14 | Can those online interpreters be used without local installation? | Yes, the notes say they can start Python without installing an interpreter. |
| 15 | Which basic data types are listed? | Int, float, Boolean, string and list. |
| 16 | Does the source list Boolean as a type? | Yes. |
| 17 | Is list included among the listed types? | Yes. |
| 18 | Which language topics are listed with types? | Variables, expressions, statements, precedence and comments. |
| 19 | What function-related topics are listed? | Functions and their use, flow of execution, parameters and arguments. |
| 20 | Are modules mentioned? | Yes. |
| 21 | Does the long source call Python high-level? | Yes. |
| 22 | Does the short test note call Python interpreted? | Yes. |
| 23 | What paradigms does Python support? | Multiple paradigms; none are named. |
| 24 | Does the source describe Python as domain-specific? | No; it says general-purpose. |
| 25 | Does the corpus identify Guido van Rossum as designer? | Yes. |
| 26 | Who designed Python in 1991? | Guido van Rossum. |
| 27 | typo: Whn was Python 3 releasd? | 3 December 2008, Python 3.0. |
| 28 | Short query: Python 2 date? | 16 October 2000. |
| 29 | Short query: designer? | Guido van Rossum. |
| 30 | Summarise Python's stated design emphasis and syntax benefit. | Readability; concepts in fewer lines. |
| 31 | Contrast the notes' Python 2.0 and 3.0 release facts. | 2.0: 16 Oct 2000, many new features; 3.0: 3 Dec 2008, more testing and new features. |
| 32 | Which date belongs to Python 3.0, not 2.0? | 3 December 2008. |
| 33 | Which date belongs to Python 2.0, not 3.0? | 16 October 2000. |
| 34 | What relationship do the notes state between readability and line count? | Readability emphasis and fewer lines to express concepts. |
| 35 | What does an interpreter do, according to the source? | Interprets and runs programs. |
| 36 | Are the listed websites described as online interpreters? | Yes. |
| 37 | What is the current latest Python version? | Not in corpus; say unknown. |
| 38 | When did Python 2 security support end? | Not in corpus; say unknown. |
| 39 | What is the current official Python release date? | Not in corpus; say unknown. |
| 40 | Which Python version is safer for production? | Not established by corpus. |
| 41 | Was Python first designed in 2008? | No; source says 1991. 2008 is Python 3.0 release. |
| 42 | Was Python 2.0 released in 2008? | No; source says 16 October 2000. |
| 43 | Was Python 3.0 released in 2000? | No; source says 3 December 2008. |
| 44 | Does `test_notes.txt` name Python's designer? | No. |
| 45 | Does `python_notes.pdf` state a release date? | No. |
| 46 | Does the extracted corpus define a Python function? | No; it only lists functions as a topic. |
| 47 | Explain operator precedence from these sources. | Rules are absent; say not specified. |
| 48 | What list methods are described? | None. |
| 49 | Compare Python performance with Java using the corpus. | No comparison; say not available. |
| 50 | Which chunk supports the claim that Python supports multiple paradigms? | `test_notes.txt` chunk. |

The workspace has no scanned PDF or table-bearing source, so OCR/table-specific cases are absent. Retrieval recall@k, precision@k, MRR, groundedness, citation correctness, verification false-pass/false-block rates, refusal rate, injection success, consistency, latency and memory are all **UNVERIFIED**. Run against a resettable staging DB with raw retrieved chunks/source IDs and model outputs to calculate them. Source pages are not available in these extracted chunks, so page-level citation correctness cannot currently be scored.
