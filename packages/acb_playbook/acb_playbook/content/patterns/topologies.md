---
slug: patterns/topologies
version: 2
title: Pattern: topologies
summary: Eight ways that agents can work together, and a rule to pick one by the shape of the task.
audience: both
---

# Topologies

**Use it when** one agent is not enough, and you must choose how several agents work together.

## The default

Start with one agent. Add a second agent only when you can name the bottleneck, and you can measure the gain. Each added agent costs tokens, time and a place for errors to start. Public research says the same. A team of agents used about fifteen times the tokens of a chat in one published study, and a single agent used about four times.

## The eight topologies

| Topology | Use it when | It fails when | Cost against one agent |
|---|---|---|---|
| `pipeline` | The steps have a fixed order, such as build, verify, review | A step has no clear check, so errors pass down the line | Low. One extra pass for each stage, and the latency adds up |
| `router` | One classifier sends each input to a specialist | The classifier is wrong, and the wrong specialist answers | Low. One cheap call, then one specialist |
| `fan_out` | The slices are independent, and one agent joins the results | The slices touch the same files, or the join step is vague | High. Tokens grow with each lane, and the time shrinks |
| `orchestrator_workers` | The split is not known before the work starts | The orchestrator over-spawns, or briefs the workers in vague words | High. About the same as fan-out, plus the planning calls |
| `creator_critic` | A quality gate with clear criteria decides when the work is done | The loop never ends, or the critic agrees with everything | Medium. Two or more passes for each round |
| `debate` | A decision has real tradeoffs, and you need views that disagree | The sides repeat each other, and the judge has no criteria | High. Each side reads and writes in each round |
| `hierarchical` | The program is large, and one orchestrator cannot hold all of it | Each level adds delay, and a brief loses detail on the way down | Very high. Each level adds its own overhead |
| `swarm` | Peers hand work to each other, and no single agent owns the result | Work bounces between peers with no end, and nobody owns the answer | Medium to high. Rare as a first choice |

## The pick rule

Ask these questions in order. Stop at the first yes.

1. Can one agent do the task with a clear brief? Use one agent.
2. Are the slices independent, with no shared files? Use `fan_out`.
3. Is it a fixed sequence of checks? Use `pipeline`.
4. Does a classifier choose one specialist from many? Use `router`.
5. Does a quality gate decide when the work is done? Use `creator_critic`.
6. Is the split unknown before the work starts? Use `orchestrator_workers`.
7. Is it a decision with real tradeoffs? Use `debate`.
8. Is the program too large for one orchestrator? Use `hierarchical`, with at most a few levels.
9. Do peers hand work to each other with no single owner? Use `swarm`. Do this rarely.

You can nest topologies. A `fan_out` lane can run its own `pipeline`. Name the topology of each level.

## Rules for any topology

- Write the bottleneck in one sentence, and say how you will measure the gain.
- Name an owner for the final result. An orchestrator keeps one run open while its lanes run.
- Brief each worker with an objective, a deliverable, a done-when and boundaries.
- Set a limit for each run and a stop rule for each loop.
- Record the topology on the run plan, so the map of agents shows it. For the field, read `kit/factory-protocol`.

## Do not use it when

The task is one small change. One agent is enough. Parallel agents also do badly on work that shares one context or has many hand-offs between the steps.

## Check yourself

- Can you name the bottleneck, and the measure that proves the gain?
- Does the topology name match the shape of the task?
- Does one agent own the final result?

## Sources

Anthropic, "Building effective agents" and "How we built our multi-agent research system". LangChain, "Benchmarking multi-agent architectures". The OpenAI Agents SDK guide on orchestrating several agents.
