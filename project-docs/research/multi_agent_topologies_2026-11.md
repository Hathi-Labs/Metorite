# Multi-agent topologies: what the public sources say (2026-11)

This record holds the evidence behind `specs/orchestration_playbook.md` §6e. It owns no work and no status. The spec owns the catalog. Task 4138 asked for it. Every fact below comes from a page that the author read on 2026-11-28, unless the line says "not confirmed".

## 1. The sources

### 1.1 Anthropic, "Building effective agents"

Link: https://www.anthropic.com/engineering/building-effective-agents

- **Pipeline.** "Prompt chaining" splits a task into fixed steps, with optional checks between them. It trades latency for accuracy.
- **Router.** "Routing" classifies an input and sends it to a specialist. It also sends simple questions to a cheaper model.
- **Fan-out.** "Parallelization" has two forms. Sectioning runs independent subtasks together. Voting runs one task several times.
- **Orchestrator and workers.** A central model splits a task that nobody can predict, and it delegates. A multi-file code change is the example.
- **Creator and critic.** "Evaluator-optimizer" loops a generator and a critic. It fits clear criteria where refinement measurably helps.
- **Autonomous agents.** They cost more, and errors compound across turns. The page advises sandboxes, guardrails, human checkpoints and stop conditions.
- **The default.** Use the simplest solution that works. Add complexity only when it demonstrably improves outcomes.

### 1.2 Anthropic, "How we built our multi-agent research system"

Link: https://www.anthropic.com/engineering/multi-agent-research-system

- **Orchestrator and workers.** A lead agent plans, starts sub-agents in parallel and synthesizes their findings.
- **Cost.** An agent uses about four times the tokens of a chat. A multi-agent system uses about fifteen times. Token use alone explained about 80% of the variance on one benchmark.
- **Gain.** A lead with sub-agents beat a single agent by 90.2% on the internal research eval.
- **Fit.** It suits breadth-first work that parallelizes, and high-value tasks. It fits badly where agents share context or depend on each other. Most coding tasks are an example.
- **Failures.** Early agents over-spawned sub-agents for simple queries. Vague delegation caused duplicate work and gaps. Errors compound in long runs. Debugging is harder.

### 1.3 LangChain, "Benchmarking multi-agent architectures"

Link: https://www.langchain.com/blog/benchmarking-multi-agent-architectures (the old address blog.langchain.com redirects here)

- **Single agent, swarm, supervisor.** The test used gpt-4o on a modified retail benchmark with distractor domains.
- **Result.** The single agent fell off sharply with two or more distractor domains. Swarm slightly beat supervisor in every test.
- **Cost.** Supervisor used more tokens than swarm, because of a "translation" step. Sub-agents cannot speak to the user directly.
- **Reading.** Swarm and supervisor stay flat as the domains grow. The single agent does not.

### 1.4 LangChain, multi-agent patterns

Link: https://docs.langchain.com/oss/python/langchain/multi-agent

- **Patterns.** Subagents, handoffs, skills, router and a custom workflow. The page says to mix them.
- **Router.** It classifies, runs specialists in parallel and combines the results. It has no multi-hop series.
- **Subagents.** The main agent keeps all routing. It fits parallel work and distributed development.
- **Handoffs.** The active agent changes through a state variable. They fit a user who talks to the active agent. This is close to a swarm.
- **Calls.** For a multi-domain request, subagents and router used about 9K tokens. Handoffs used about 14K or more. The page gives a table of the calls for each pattern.

### 1.5 CrewAI, processes

Link: https://docs.crewai.com/concepts/processes

- **Sequential.** Tasks run in list order. Each output is context for the next. This is a `pipeline`.
- **Hierarchical.** A manager agent plans, delegates and validates. Tasks are not pre-assigned. This is `hierarchical` or `orchestrator_workers`.
- **Guidance.** The page gives no rule for when to use each. The pick rule in the spec is the author's own reading.

### 1.6 AG2 (AutoGen), group chat

Link: https://docs.ag2.ai/latest/docs/user-guide/advanced-concepts/orchestration/group-chat/introduction/

- **Group chat.** Several agents share one context. A pattern picks the next speaker. The page names Auto, RoundRobin, Random and Manual.
- **Fit.** It fits more than two agents with complementary roles. Two-agent chats suit simple exchanges. Sequential chats suit fixed workflows.
- **Reading.** An Auto group chat with handoffs is close to a `swarm`. A group chat of opposed views is close to a `debate`, but the page does not say so. Not confirmed.

### 1.7 OpenAI Agents SDK, orchestrating several agents

Link: https://openai.github.io/openai-agents-python/multi_agent/

- **Agents as tools.** A manager keeps control and calls specialists. Use it when one agent owns the final answer. This is `orchestrator_workers`.
- **Handoffs.** A triage agent passes the conversation to a specialist, which then answers. This is a `router`, or one hop of a `swarm`.
- **Code-driven or model-driven.** Code-driven flow gives a predictable cost and speed. Model-driven flow suits open tasks. Independent tasks can run in parallel.

### 1.8 Google ADK, agents and workflows

Link: https://adk.dev/workflows/ (the old address google.github.io/adk-docs redirects, and the old multi-agent page now points here)

- **Template workflows.** Sequential, loop and parallel give a fixed and predictable order.
- **Coordinator.** One agent routes work to sub-agents at run time.
- **Graph and dynamic.** Graph workflows branch. Dynamic workflows use full code control.
- **Not confirmed.** The page lists no hierarchical or generator-critic pattern. The older ADK multi-agent page did list them, but the author could not read it.

## 2. Synthesis

1. **Every source starts simple.** Anthropic says to add complexity only when it helps. LangChain's benchmark shows a single agent failing only as the context grows.
2. **The names agree more than they differ.** Prompt chaining, sequential and pipeline are one shape. Supervisor, manager, coordinator, orchestrator and "agents as tools" are one shape. Handoffs and swarm are one shape.
3. **Cost is a multiple of one agent.** Anthropic gives about four times for an agent and about fifteen times for a team, against a chat. Treat the numbers as rough, and as a result for research tasks.
4. **Parallel work needs independent slices.** Anthropic names shared context as a poor fit. OpenAI says independent tasks can run in parallel.
5. **The main failure is vague delegation.** Over-spawning, duplicate work and loops that never end follow from it.
6. **Debate and hierarchical have the thinnest evidence.** Only CrewAI names a hierarchical process. No source above confirms a debate topology with a measured gain. The spec rows for them are the author's synthesis.

## 3. What the author could not confirm

- The old LangGraph page `langchain-ai.github.io/langgraph/concepts/multi_agent/` only redirected. The network, supervisor and hierarchical wording of that page is not confirmed here.
- No source gave a latency multiple. The spec gives only a rough token multiple, and a qualitative latency note.
- The cost column for `debate`, `hierarchical`, `creator_critic` and `swarm` is an estimate. It comes from the number of calls, not from a measurement.
