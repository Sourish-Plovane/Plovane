export function hue(
  red: number,
): { r: number; g: number } {
  return { r: red, g: 0 };
}

const f = (x: number): { y: number } => {
  return { y: x };
};
