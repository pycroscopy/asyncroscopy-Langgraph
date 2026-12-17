# How the code is put together

README.md says how to use the workflow server. This file says which module does what, and which rules the code keeps.

## A run, from request to microscope

1. An agent or the command line asks for a workflow by name. `server.py` is the MCP server and `__main__.py` is the command line.
2. `library.py` finds the workflow's JSON in SQLite, and `graph.py` checks it.
3. `graph.py` builds a LangGraph from the JSON. Each node runs through `walk_workflow.Runner`, which keeps the time limit, the trace and the settings to restore.
4. An `act` or `read` node calls a role on a `Scope`. A `step` node calls a function in `steps.py`. An `agent` node starts a model in `agents.py`.
5. The scope turns the role into a call to the instrument and checks that the setting arrived.

## Modules

| Module | What it holds |
|---|---|
| `roles.py` | The roles, their units and limits, and the checks on values |
| `expressions.py` | The `{node.output}` expressions in a workflow |
| `steps.py`, `file_steps.py` | The calculations. `file_steps.py` holds those that write files |
| `scope.py` | `Scope`, and `DirectScope` for AutoScript |
| `mcp_scope.py` | `McpScope`, the roles on an asyncroscopy MCP server. Its table `SETTINGS` says which tools set and read each role |
| `edmore_scope.py` | `EdmoreScope`, which adds EDMORE's own tools |
| `tiled_data.py` | `TiledData`, which reads raw counts from asyncroscopy's data server |
| `call_mcp_server.py` | `Link`, one connection to an MCP server |
| `servers.py` | `Connected`, all servers in the config, with one of them as the microscope |
| `walk_workflow.py` | `Runner`, which runs a workflow without LangGraph |
| `graph.py` | `Workflow` and `Agent`, and `Job`, which runs them through LangGraph |
| `graph_checks.py` | The checks on inputs and edges that need no library |
| `library.py` | The database of proven workflows, drafts, runs, lessons and tries |
| `authoring.py` | What the tools `find_nodes`, `view_workflow` and `draft_workflow` answer |
| `read_spec.py` | Reads a workflow as a model sends it, and repairs the usual slips in its JSON |
| `node_cards.py` | The cards that `find_nodes` shows |
| `search.py`, `units.py` | The search, and the lengths in a request |
| `agents.py` | The model behind an agent node |
| `skill_source.py` | `Skills`, the link to the `agent_skills` server: brings `.md` skills in as agent drafts, saves changed ones, and records each run in a skill's timeline |
| `model_writes_workflows.py` | `Author`, a model that writes workflows through the server's tools |
| `proving.py`, `challenge.py`, `export.py`, `run_receipts.py` | Judging a workflow on a challenge task, and the skill files |
| `event_log.py` | The log of model calls, tool calls, nodes and runs |
| `save_training_data.py` | Conversations kept for fine-tuning |
| `json_lines.py` | Adds lines to a file that several programs write |

## Agent skills

`agent_skills/` is a separate package and MCP server (`python -m agent_skills`) for skills as Markdown files. It imports nothing from `workflow_server`, so it can move to another repository. A file holds a YAML header with the agent's inputs, answer and tools, then its skill text with a `## Lessons` section, then a timeline of runs below a marker. Only the part above the marker is the skill: a run adds a line and leaves the hash alone, while a new lesson changes the hash and needs a new proof. It is an optional extra and plays no part in the challenge requirements or the submission. Without a `skills:` key in the config it is off. Set `skills: {folder: agent_skills}` to use the repository's folder (a relative folder is read from the repository, not the current directory), or `skills: {url: ...}` for a running server.

## Rules the code keeps

- Workflows name roles, never the tools of one instrument. Roles use metres, radians and seconds.
- Units are converted in three places only: the scopes, `challenge.py` for the scorer, and `units.py` for lengths in a request.
- A workflow without agent nodes never calls a model.
- `DirectScope` refuses any AutoScript server that does not call itself a twin.
- The files in `skills/` are generated. Change the source and export again.
- An exported skill holds `roles`, `expressions`, `steps`, `scope` and `walk_workflow`. These five may import only the standard library, numpy, scipy and scikit-image.
- The library serves a workflow only when a judge passed it on at least 3 seeds without an error.
- Skills from `agent_skills` enter the drafts only. A running agent reads its skill and Lessons, never its timeline.
- Skills never reach the challenge submission: export and both judges refuse any workflow with an agent in it.
