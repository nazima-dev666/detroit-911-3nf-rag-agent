# Reflection

**What worked well**
- Normalising the data first made the agent's job easier: clear table names and keys, and short descriptions per column, gave Gemini what it needed.
- Putting real category and outcome values into Chroma stopped the model from inventing values like 'Assault' instead of 'ASSAULT'.
- Testing against gold SQL showed real mistakes instead of "the answer looks fine".

**What went wrong and what we learned**
- Our first load used `pandas.to_sql(if_exists='replace')`. It silently created tables **without primary and foreign keys**, although the model in Workbench had them. Lesson: create the schema with SQL first, then append data, and check `information_schema`.
- Replacing empty addresses with 'UNKNOWN ADDRESS' made a fake address the biggest "hotspot". Lesson: placeholders become data; look for a better source column (here `location`).
- The agent answered "no priority 1 calls" because priority is stored as 10–19. The SQL was valid, the answer was wrong. Lesson: the RAG must describe the meaning of codes, not only column types.
- Our safety filter was too strict and blocked a correct `WITH` query. Lesson: security rules need tests for allowed queries too.
- We first wrote the password and API key in the code. Lesson: keep secrets in `.env` and in `.gitignore` from day one.

**What we would do next**
- Merge address spelling variants and add a precinct lookup table.
- Show a map of hotspots in the app.
- Add more hold-out questions and track accuracy after every change to the prompt or the examples.

**Team roles**
- Aike: 3NF schema design, ER diagram and ER audit, business problems, RAG schema descriptions and the 15 question/SQL examples, testing the agent, documentation.
- Nazima: data cleaning and loading, views and stored procedures, RAG index and agent, web app.
