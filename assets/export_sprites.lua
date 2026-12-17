-- Exports assets/work/*.aseprite into assets/sprites/ as individual 1x PNGs.
--
-- The .aseprite files keep every variant of a sprite as a stacked layer
-- (all layers share one frame and one canvas size), with generic layer
-- names ("Layer 1", "Layer 2 Copy"...). This manifest is the one place
-- that says which layer is which variant, and what file it becomes. To
-- add or rename a sprite, edit MANIFEST below and re-run:
--
--     cd <repo root>
--     "<path>/Aseprite.exe" -b --script assets/export_sprites.lua
--
-- (Steam install: C:\Program Files (x86)\Steam\steamapps\common\Aseprite\Aseprite.exe)
--
-- Rules:
--   * `layers` are 1-based, bottom-to-top as Aseprite's timeline numbers
--     them from the bottom. More than one number = those layers composited
--     in that order (e.g. radio_on = ring + tick mark).
--   * A layer is exported whether or not it is visible in the .aseprite
--     (window controls' close "X" is a hidden layer on purpose).
--   * Output keeps the full canvas of its source file - nothing is
--     trimmed - so every icon in a set shares one size and keeps its
--     pixel alignment.
--   * Re-running overwrites; it never deletes files, so a sprite removed
--     from the manifest has to be deleted from assets/sprites by hand.

local ROOT = app.fs.currentPath           -- run from the repo root
local SRC = app.fs.joinPath(ROOT, "assets", "work")
local OUT = app.fs.joinPath(ROOT, "assets", "sprites")

local MANIFEST = {
  { src = "brushes", sprites = {
      { name = "tools/brush_color",     layers = {1} },
      { name = "tools/brush_layer",     layers = {2} },
      { name = "tools/brush_selection", layers = {3} },
  }},
  { src = "buckets", sprites = {
      { name = "tools/bucket_color",     layers = {2} },
      { name = "tools/bucket_layer",     layers = {1} },
      { name = "tools/bucket_selection", layers = {3} },
  }},
  { src = "eyedropper", sprites = {
      { name = "tools/eyedropper_color", layers = {1} },
      { name = "tools/eyedropper_layer", layers = {2} },
  }},
  -- The four marching-ant corner marks drawn around the active tool.
  { src = "selector", sprites = {
      { name = "tools/active_corners", layers = {1} },
  }},

  -- Mode-button pieces (Addition/Subtraction/...). Cut into left/right
  -- caps and a stretchable middle by the UI, not used whole: "square" is
  -- for a button's joins to its neighbours, "round" for the outer ends of
  -- a group. "selected" is the blue state.
  { src = "bubbles", sprites = {
      { name = "controls/segment_square",          layers = {1} },
      { name = "controls/segment_round",           layers = {2} },
      { name = "controls/segment_square_selected", layers = {3} },
      { name = "controls/segment_round_selected",  layers = {4} },
  }},
  { src = "buttons", sprites = {
      { name = "controls/button_undo", layers = {1} },
      { name = "controls/button_redo", layers = {2} },
  }},
  -- Canvas / Layer / Mesh view tabs.
  { src = "tabs", sprites = {
      { name = "controls/view_tab_active",   layers = {1} },
      { name = "controls/view_tab_inactive", layers = {2} },
  }},
  -- Contiguous / Diagonals toggles. "mark" is the tick alone, for
  -- composing; "on" is ring + mark.
  { src = "tick", sprites = {
      { name = "controls/radio_off",  layers = {1} },
      { name = "controls/radio_mark", layers = {2} },
      { name = "controls/radio_on",   layers = {1, 2} },
  }},

  { src = "window controls", sprites = {
      { name = "window/minimize", layers = {2} },
      { name = "window/maximize", layers = {1} },
      { name = "window/close",    layers = {3} },
  }},

  -- Swatch frames: the interior is transparent, so the palette colour is
  -- filled in underneath.
  { src = "smallpalette", sprites = { { name = "palette/swatch_small", layers = {1} } } },
  { src = "bigpalette",   sprites = { { name = "palette/swatch_large", layers = {1} } } },

  -- "inline": a vertical bar between items on one row ("Color |").
  -- "rule":   a horizontal line 1px thick, 4px wide, padded to 5px tall
  --           with the panel colour - tile it sideways to any length
  --           (section rules, underlines). (The source file for this one
  --           is called "vertical divider": it divides things vertically.)
  { src = "divider",          sprites = { { name = "dividers/divider_inline", layers = {1} } } },
  { src = "vertical divider", sprites = { { name = "dividers/divider_rule",   layers = {1} } } },
}

-- Whole-screen design references, flattened (visible layers only). Not
-- used by the app - they're what the UI is being rebuilt to match.
local REFERENCES = {
  { src = "plate a pixel ui", name = "reference/ui_mockup" },
  { src = "mesh popup",       name = "reference/mesh_popup" },
}

-- Art that only exists drawn into the full mockup, not as a sprite file of
-- its own: `rect` (x, y, width, height) of the flattened mockup, keeping
-- only the dark outline pixels (everything else becomes transparent).
local CROPS = {
  { src = "plate a pixel ui", name = "controls/swap", rect = {703, 102, 10, 5} },
}

local function save(image, name)
  local path = app.fs.joinPath(OUT, name .. ".png")
  app.fs.makeAllDirectories(app.fs.filePath(path))
  image:saveAs(path)
  print("wrote " .. name .. ".png  (" .. image.width .. "x" .. image.height .. ")")
end

for _, entry in ipairs(MANIFEST) do
  local spr = Sprite{ fromFile = app.fs.joinPath(SRC, entry.src .. ".aseprite") }
  for _, sprite in ipairs(entry.sprites) do
    local image = Image(spr.width, spr.height, spr.colorMode)
    for _, index in ipairs(sprite.layers) do
      local layer = spr.layers[index]
      assert(layer, entry.src .. ".aseprite has no layer " .. index)
      local cel = layer.cels[1]
      if cel then image:drawImage(cel.image, cel.position) end
    end
    save(image, sprite.name)
  end
  spr:close()
end

for _, ref in ipairs(REFERENCES) do
  local spr = Sprite{ fromFile = app.fs.joinPath(SRC, ref.src .. ".aseprite") }
  local image = Image(spr.spec)
  image:drawSprite(spr, 1)
  save(image, ref.name)
  spr:close()
end

for _, crop in ipairs(CROPS) do
  local spr = Sprite{ fromFile = app.fs.joinPath(SRC, crop.src .. ".aseprite") }
  local flat = Image(spr.width, spr.height, ColorMode.RGB)
  flat:drawSprite(spr, 1)
  local x0, y0, w, h = table.unpack(crop.rect)
  local image = Image(w, h, ColorMode.RGB)
  for y = 0, h - 1 do
    for x = 0, w - 1 do
      local c = flat:getPixel(x0 + x, y0 + y)
      local pc = app.pixelColor
      if pc.rgbaR(c) + pc.rgbaG(c) + pc.rgbaB(c) < 150 then image:drawPixel(x, y, c) end
    end
  end
  save(image, crop.name)
  spr:close()
end
