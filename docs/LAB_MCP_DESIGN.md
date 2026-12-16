# Proposed MCP architecture for long-running experiments

Design discussed on December 16, 2026. The website currently calls the printer and pump drivers directly. The repository also has a standalone printer MCP server. The shared device interface, experiment runner and Raman instrument connection below are proposed work.

```mermaid
flowchart TB
    operator["Operator"] <--> codex["Codex"]
    codex <-->|"Scientific question and proposed protocol"| scientist["Scientist agent"]
    subgraph mac["Lab Mac"]
        experiment["Experiment MCP tools"]
        runner["Persistent experiment runner"]
        log[("Run journal and spectra")]
        devices["Shared device MCP tools"]
        experiment <--> runner
        runner <-->|"Approved steps and device replies"| devices
        runner <--> log
    end
    codex <-->|"Approved plan, progress, pause or stop"| experiment
    codex <-->|"Individual device commands"| devices
    website["Lab Agents website"] <--> devices
    devices <-->|SSH| printer["Printer"]
    devices <-->|USB serial| nano["Arduino Nano and pumps"]
    devices <-->|"Instrument interface to be confirmed"| raman["Raman instrument"]
```

The scientist proposes measurements, intervals, controls and stopping conditions. The operator reviews the plan in Codex. The runner on the Mac owns the schedule and records what actually ran, so closing the chat does not interrupt an experiment. Steps requiring movement or dispensing wait for their respective operator approvals. The scientist can interpret recorded spectra and propose revisions for review.

The website and Codex should see the same instrument state, including a running pump or a pending move. Each physical device connection should have one owner. The Raman model and its supported commands still need to be confirmed.
