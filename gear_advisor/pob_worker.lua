-- Keeps Path of Building's calculation engine loaded and answers one JSON request per
-- line on stdin with one line on stdout. Run from the engine's src directory.
local reply = io.stdout
-- The engine prints progress with print(); stdout is the reply channel.
print = function() end

package.preload["lua-utf8"] = function()
	-- Without its window the engine only formats numbers and plain item text, which the
	-- byte-wise string library handles; this stands in for the compiled utf8 module.
	local u = {}
	for k, v in pairs(string) do u[k] = v end
	function u.next(s, i, step)
		local n = (i or 0) + (step or 1)
		if n < 1 or n > #s then return nil end
		return n
	end
	return u
end

local ok, err = pcall(dofile, "HeadlessWrapper.lua")
local dkjson = require("dkjson")

local function send(t)
	reply:write("@@", dkjson.encode(t), "\n")
	reply:flush()
end

if not ok or not build then
	send({ ready = false, error = tostring(err or (__mainObject__ and __mainObject__.promptMsg) or "engine did not start") })
	return
end

local KEYS = { "CombinedDPS", "TotalEHP", "Life", "Mana", "Spirit", "EnergyShield", "Evasion", "Armour",
	"FireResist", "ColdResist", "LightningResist", "ChaosResist", "Str", "Dex", "Int" }

local function numbers(output)
	local t = {}
	for _, k in ipairs(KEYS) do
		local v = output[k]
		if type(v) == "number" and v == v and v ~= math.huge and v ~= -math.huge then t[k] = v end
	end
	return t
end

local gameIdToGem

local function gemFor(gameId)
	if not gameIdToGem then
		gameIdToGem = {}
		for id, gem in pairs(build.data.gems) do
			gameIdToGem[gem.gameId or id] = id
			gameIdToGem[id] = gameIdToGem[id] or id
		end
	end
	return gameIdToGem[gameId]
end

-- The highest level of a gem the character could have, no higher than asked for; nil
-- when the character is too low for the gem at all.
local function gemLevel(gem, wanted, characterLevel)
	local levels = gem.grantedEffect and gem.grantedEffect.levels or {}
	for level = math.min(wanted, #levels), 1, -1 do
		if (levels[level].levelRequirement or 0) <= characterLevel then return level end
	end
	return nil
end

local function recalc()
	build.buildFlag = true
	runCallback("OnFrame")
end

local calcFunc, skipped

local function load(req)
	newBuild()
	skipped = {}
	build.characterLevelAutoMode = false
	build.characterLevel = req.level
	build.controls.characterLevel:SetText(req.level)
	build.spec:ImportFromNodeList(req.class, nil, nil, 0, req.nodes or {}, {}, {}, {})
	for id, attribute in pairs(req.attributes or {}) do
		id = tonumber(id)
		if build.spec.allocNodes[id] then
			local index = build.spec:GetAttributeIndexForNodeId(id, attribute)
			if index > 0 then build.spec:SwitchAttributeNode(id, index) end
		end
	end
	local items = build.itemsTab
	for slot, raw in pairs(req.items or {}) do
		local item = new("Item"):Item(raw)
		if item.base and items.slots[slot] then
			items:AddItem(item, true)
			items.slots[slot]:SetSelItemId(item.id)
		else
			skipped[#skipped + 1] = slot
		end
	end
	items:PopulateSlots()
	local skills = build.skillsTab
	local added = {}
	for _, group in ipairs(req.skills or {}) do
		local entry = { label = "", enabled = true, gemList = {} }
		for position, wanted in ipairs(group) do
			local gemId = gemFor(wanted.id)
			local gem = gemId and build.data.gems[gemId]
			local level = gem and gemLevel(gem, wanted.level or 1, req.level)
			if level then
				entry.gemList[#entry.gemList + 1] = { gemId = gemId, nameSpec = gem.name,
					level = level, quality = 0, enabled = true, count = 1, corrupted = false,
					corruptLevel = 0, enableGlobal1 = true, enableGlobal2 = true }
			elseif position == 1 then
				-- Supports have nothing to support without their skill.
				break
			end
		end
		if #entry.gemList > 0 then
			table.insert(skills.socketGroupList, entry)
			skills:ProcessSocketGroup(entry)
			added[#added + 1] = #skills.socketGroupList
		end
	end
	recalc()
	build.characterLevel = req.level
	recalc()
	-- The guide does not say which skill is the main one: the one that deals the most is.
	local best, bestDamage = build.mainSocketGroup, build.calcsTab.mainOutput.CombinedDPS or 0
	for _, index in ipairs(added) do
		build.mainSocketGroup = index
		recalc()
		local damage = build.calcsTab.mainOutput.CombinedDPS or 0
		if damage > bestDamage then best, bestDamage = index, damage end
	end
	build.mainSocketGroup = best
	recalc()
	local base
	calcFunc, base = build.calcsTab:GetMiscCalculator()
	local mainGroup = skills.socketGroupList[build.mainSocketGroup]
	return { ok = true, base = numbers(base), skipped = skipped, level = build.characterLevel,
		points = build.spec:CountAllocNodes(),
		skill = mainGroup and mainGroup.displayLabel or nil }
end

local function compare(req)
	if not calcFunc then return { ok = false, error = "no character loaded" } end
	local item = new("Item"):Item(req.raw)
	if not item.base then return { ok = false, error = "item not understood" } end
	if not build.itemsTab.slots[req.slot] then return { ok = false, error = "slot not modelled" } end
	return { ok = true, base = numbers(calcFunc({})),
		new = numbers(calcFunc({ repSlotName = req.slot, repItem = item })) }
end

send({ ready = true })
for line in io.lines() do
	local req = dkjson.decode(line)
	if type(req) ~= "table" or req.cmd == "quit" then break end
	local handler = req.cmd == "load" and load or req.cmd == "compare" and compare
	if handler then
		local good, result = pcall(handler, req)
		send(good and result or { ok = false, error = tostring(result) })
	else
		send({ ok = false, error = "unknown command" })
	end
end
