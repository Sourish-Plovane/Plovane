local M = {}

-- Clamp a number.
function M.clamp(x, lo, hi)
  if x < lo then return lo end
  return x
end

local function helper(t)
  for i = 1, #t do
    print(t[i])
  end
end

return M
