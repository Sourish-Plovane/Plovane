//! Shapes and their areas.
use std::fmt;

/// Anything with an area.
pub trait Shape {
    fn area(&self) -> f64;

    /// Perimeter, if the shape knows it.
    fn perimeter(&self) -> Option<f64> {
        None
    }
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub struct Circle {
    pub radius: f64,
}

#[derive(Debug)]
pub struct Rect(pub f64, pub f64);

pub enum Kind {
    Round,
    Square { side: f64 },
}

impl Circle {
    pub const UNIT: Circle = Circle { radius: 1.0 };

    pub fn new(radius: f64) -> Self {
        Circle { radius }
    }

    pub fn scaled(
        &self,
        factor: f64,
    ) -> Self {
        Circle { radius: self.radius * factor }
    }
}

impl Shape for Circle {
    fn area(&self) -> f64 {
        std::f64::consts::PI * self.radius * self.radius
    }

    fn perimeter(&self) -> Option<f64> {
        Some(2.0 * std::f64::consts::PI * self.radius)
    }
}

impl<'a> fmt::Display for Rect {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "Rect {{ {} x {} }}", self.0, self.1)
    }
}

impl Shape for Rect {
    fn area(&self) -> f64 { self.0 * self.1 }
}

pub mod util {
    use super::Shape;

    pub fn total<S: Shape>(shapes: &[S]) -> f64 {
        shapes.iter().map(|s| s.area()).sum()
    }

    pub(crate) fn largest<'a, S>(shapes: &'a [S]) -> Option<&'a S>
    where
        S: Shape,
    {
        shapes
            .iter()
            .max_by(|a, b| a.area().partial_cmp(&b.area()).unwrap())
    }
}

macro_rules! square {
    ($side:expr) => {
        Rect($side, $side)
    };
}

pub async fn load(path: &str) -> std::io::Result<String> {
    let text = std::fs::read_to_string(path)?;
    let open = '{';
    let _ = open;
    Ok(text)
}

const fn double(x: u32) -> u32 {
    x * 2
}

pub unsafe extern "C" fn raw_area(r: *const Rect) -> f64 {
    (*r).0 * (*r).1
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn circle_area() {
        assert!((Circle::new(1.0).area() - 3.14159).abs() < 1e-3);
    }
}
