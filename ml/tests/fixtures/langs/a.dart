class Counter {
  int value = 0;

  /// Bump it.
  void increment(int by) {
    value += by;
  }

  Future<String> load() async {
    return '';
  }
}
