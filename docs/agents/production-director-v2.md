# Production Director V2 checkpoint

This correction addresses the decisions exposed by the Rainline Exchange review. The prior scene remains a baseline. The frozen effectiveness pilot and its treatment are a separate experiment with zero production runs and no effectiveness verdict.

## Specialist audit and changes

The pre-change skill definitions were compared against the installed host copies in the active agents skill directory. The following installed instructions all match the repository baseline `765ab025deeadbf4f4fa12058921f0e38d9140e8` after line-ending normalization. The original packages remain available at that Git revision and the archived treatment retains its own pinned files.

| Instruction and observed issue | Revision |
| --- | --- |
| Director 4.0.0 prescribed lanes, a factory path, fixed asset budgets and a four-view hero review. In Rainline, reading the director left the review optional in practice. | Director 5.0.0 leads with the brief, classification, target renderer, review stops and bounded repair. It routes to existing specialists by decision and keeps the factory as one route. |
| Kitbash director 3.0.0 assigned fixed scan, local reconstruction or parametric lanes by category. It repeated hero inspection instructions and defaulted to generalized weathering. | Kitbash 4.0.0 chooses by nearest view and function, ranks a bounded pool of authorized candidates, and explicitly routes curved hero forms to precision surfaces, subdivision, direct or hybrid work where appropriate. It shares the director's review. |
| Ground 4.0.0 assumed a wet slab, raised curb and distant silhouette ring. Urban dressing 4.0.0 focused on generator placement. | Both 4.1.0 establish grade, structural and service relationships, real mounts, route clearance and representative inspection before using presets. |
| Trim/ORM 1.0.0 used a universal modular trim rule and draw-call claim. | 1.1.0 keeps the baker and chooses trims by actual section, repetition and seam visibility. The material guidance covers physical mapping, wetness, localized wear and two lighting conditions. |
| Atmosphere 4.0.0 led with preset effects and expected log markers. | 4.1.0 starts with neutral inspection, locked camera and exposure, then motivates scene lighting and checks actual renderer output. |
| Parallax interiors offered mapped rooms and appropriate oblique checks. | Retain existing instructions. The director routes to it when an inaccessible opening still needs convincing depth. |
| Reference fidelity QA 2.0.0, reference-to-3D and graphics engineering were repository-only in the inspected host location. The latter two already support bounded technical workflows. The QA threshold belongs to its original benchmark. | QA 2.1.0 links the new evidence stops and scopes the existing benchmark rule. Retain calibrated geometry and material tools as options. |

Read the [director](../../skills/aaa-game-director/SKILL.md), [construction and surfacing](../../skills/aaa-game-director/references/production-craft.md) and [evidence contract](../../skills/aaa-game-director/references/production-evidence.md) for the maintained workflow. The gate extends the existing inspector and bounded repair path. The two existing receipt schemas admit optional V2 fields and retain their legacy fields and requirements.

## Brief examples from the three supplied references

Use the images as visual evidence of different production problems. The examples describe original components inspired by their visible construction. They do not combine the three references into a new assignment.

| Component | Visible evidence and construction decision | Surface, use and uncertainty |
| --- | --- | --- |
| Lantern street upper bay, cyberpunk street image | Visible eaves, upper railing, tall dark posts and separate utility spans sit in front of illuminated towers. Preserve the cantilevered silhouette, inset wall planes and depth of the layer order. Author a two-level bay with repeated rafters, fixed railing and separate sign, lantern and cable mounts. The first oblique player-level view must show enough depth to separate each layer. | Weathered timber, coated posts, paper lantern and paving each need their own roughness response. Lift haze before reviewing the bay. Check walkway and cable clearance at the nearest approach. The unseen eave joints, bay width and cable anchors need explicit inferred treatment. |
| Curved entrance roof, hill courtyard image | Wide upswept eaves and an ornamental ridge frame a thick beam-and-column section. Establish the ridge, span section and corner lift with separate native Blender profiles, starting with one corner. Place brackets, rafters, tile courses and ridge closures through that section before instancing. Compare profile and underside from the elevated stair and from the courtyard. | Use separate tile, timber end grain, lacquered trim and stone support. Keep shadowed joints readable under neutral light, then inspect warm lantern response. Allow stair and entrance traversal. The concealed back roof and internal load connections are inferred from the visible structure. |
| Corner service storefront, rainy alley image | Ground-floor canopy, inset openings, wall-mounted condensers, cables and lamps form a dense, readable street corner. Model one deep corner bay with masonry returns, glazing, equipment mount frames, conduits and a usable doorway. Then choose licensed equipment inserts or direct construction after checking near-camera silhouettes. | Separate masonry, glazing, awning, galvanized housings and pavement. Tie runoff to drip edges and low spots, with roughness transitions across sheltered and exposed pavement. Verify pavement, curb and entry transitions under a real approach. Hidden utility connections and room interiors remain inferred. |

## Validation and remaining scope

`python -m pytest -q tests/test_production_director.py tests/test_reference_intelligence.py tests/test_reference_intelligence_integration.py` runs synthetic evidence fixtures and existing regressions. Run `python -m foundry test --tier 1` for the broader development check. Check `python -m foundry schemas --check` for generated receipt schema drift and `python -m foundry capabilities --check` for inventory consistency.

Checkpoint results were 37 focused tests passed. The broader Tier 1 run, started before the final repair regression was added, reported 581 passed and one known failure in `test_progressive_discovery_is_compact`. The material discovery assertion expects 17 entries and sees 18, including `stage7.materials`. The single assertion was reproduced separately. Schema and capability checks passed. The proposed installation preflight completed against the six current definitions without installing them.

The fixture PNGs prove receipt validation. They do not demonstrate visual output, native functionality, or improved agent effectiveness. The gate checks supplied evidence and links it to declared revisions. An operator still judges diagnostic content, establishes that captures are authentic, records the acceptance and checks that the brief covers all important assets. A direct production route can apply the review stops without using Foundry construction operations. If the Foundry runtime itself is absent, record the review as manual and declare the machine check unavailable. The revised treatment was not enrolled in the frozen experiment.

## Proposed installation after owner review

Update only the six installed definitions under the current agents skill root and add the two director reference files. The repository-only QA revision remains discoverable in this checkout. The commands below preflight against the reviewed baseline, display the proposed file pairs, and reserve the installation step for after review. Keep the checkout on the reviewed local implementation or handoff commit. Run in PowerShell from that checkout.

```powershell
$repo = (Get-Location).Path
$skillRoot = Join-Path $env:USERPROFILE '.agents/skills'
$baseline = '765ab025deeadbf4f4fa12058921f0e38d9140e8'
$names = @('aaa-game-director', 'photoreal-kitbash-director',
  'world-ground-and-road-architect', 'urban-connector-and-dress',
  'trim-sheet-and-orm-baker', 'cinematic-atmosphere-and-fx')
$existing = @($names | ForEach-Object { "$_/SKILL.md" })
$new = @('aaa-game-director/references/production-craft.md',
         'aaa-game-director/references/production-evidence.md')
foreach ($relative in $existing) {
  $path = Join-Path $skillRoot $relative
  $original = @(git -C $repo show "${baseline}:skills/$relative") -join "`n"
  if ($LASTEXITCODE -ne 0) { throw "Cannot read the baseline for $relative" }
  $installed = ([IO.File]::ReadAllText($path) -replace "`r`n", "`n").TrimEnd("`n")
  if ($installed -cne $original.TrimEnd("`n")) { throw "Review installed changes in $path" }
}
foreach ($relative in $new) {
  if (Test-Path -LiteralPath (Join-Path $skillRoot $relative)) {
    throw "Review the existing file at $relative before installing"
  }
}
foreach ($relative in ($existing + $new)) {
  $source = Join-Path $repo "skills/$relative"
  if (!(Test-Path -LiteralPath $source -PathType Leaf)) { throw "Missing $source" }
  Get-FileHash -Algorithm SHA256 -LiteralPath $source
}
```

After owner approval, run the preflight again and apply in the same PowerShell session:

```powershell
$ErrorActionPreference = 'Stop'
$backup = Join-Path $repo ('workspace/director-v2-skill-backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
foreach ($relative in $existing) {
  $saved = Join-Path $backup $relative
  New-Item -ItemType Directory -Force -Path (Split-Path $saved) | Out-Null
  Copy-Item -LiteralPath (Join-Path $skillRoot $relative) -Destination $saved
}
foreach ($relative in ($existing + $new)) {
  $source = Join-Path $repo "skills/$relative"
  $destination = Join-Path $skillRoot $relative
  Copy-Item -LiteralPath $source -Destination $destination
  if ((Get-FileHash $source).Hash -cne (Get-FileHash $destination).Hash) {
    throw "Installed hash mismatch at $relative"
  }
}
```

Record the new digests in the production trace and start a fresh agent session. Treat any future benchmark using these skills as a separately versioned treatment, after a separate owner decision.
