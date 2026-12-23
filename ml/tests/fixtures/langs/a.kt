class Repo(val db: Db) {
    // Finds one.
    suspend fun find(id: Long): User? {
        return db.get(id)
    }
}

fun String.slug(): String {
    return lowercase()
}
