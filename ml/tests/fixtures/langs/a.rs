/// A point.
pub struct Point { x: i32 }

impl Point {
    /// Make one.
    pub fn new(x: i32) -> Self {
        Point { x }
    }
    fn lifetime<'a>(s: &'a str) -> &'a str {
        let c = '{';
        s
    }
}

pub(crate) async fn fetch(url: &str) -> Result<(), ()> {
    Ok(())
}
