# Architecture

This page states what the code does now. Mark an unbuilt part `Planned (<milestone>)`. Reasons are in `docs/decisions.md`. What else changes with a part is in `docs/map/`, if that folder exists.

## What exists now

Planned (M1): no parts yet. Name each part and its state here.

## Data flow

Planned (M1): show the path from input to output, with the format at each step.

## Modules

| Module | Does | Must not do |
|---|---|---|

## Invariants

List each rule that must stay true after every change, and the test that checks it.

## How to add a part

1. Write a failing test for the behavior.
2. Add the module, and add its row to the table in "Modules".
3. Check each invariant.
4. Update this page in the same commit.
