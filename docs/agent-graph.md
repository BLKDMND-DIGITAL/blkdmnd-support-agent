# Agent graph (generated from LangGraph)

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	plan(plan)
	act(act)
	respond(respond)
	ask(ask)
	escalate(escalate)
	__end__([<p>__end__</p>]):::last
	__start__ --> plan;
	act -.-> escalate;
	act -.-> plan;
	plan -.-> act;
	plan -.-> ask;
	plan -.-> escalate;
	plan -.-> respond;
	respond -.-> __end__;
	respond -.-> escalate;
	ask --> __end__;
	escalate --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```
