# Measure the agent

`run.py` gives Claude Code the requests a creator would make, with these tools and nothing else, and checks what was
posted. The networks are pretend: they keep their real rules but write to a temporary folder, and a script presses the
button on the approval page. Nothing leaves your computer except the conversation with Claude, which uses your plan or
your key.

```
uv run python evals/run.py PATH/TO/VIDEO --model sonnet --repeat 4 --out after.json
```

Run it before and after changing a tool or the server's instructions. Four runs of each request, Dec 11 2026, Sonnet, before and after
`add` took every network's text:

| Request | Version | Calls | Page opened after | Cost | Right |
|---|---|---|---|---|---|
| Three networks | Before | 13.0 | 25 s | $0.058 | 4 of 4 |
| | 0.3.0 | 4.0 | 14 s | $0.034 | 4 of 4 |
| Exact words given | Before | 6.2 | 16 s | $0.037 | 4 of 4 |
| | 0.3.0 | 3.0 | 10 s | $0.026 | 4 of 4 |
| In Spanish | Before | 7.0 | 18 s | $0.041 | 4 of 4 |
| | 0.3.0 | 3.2 | 12 s | $0.031 | 4 of 4 |
