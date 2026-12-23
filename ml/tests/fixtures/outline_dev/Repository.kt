package com.example.data

import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.flow

/** A stored user. */
data class User(
    val id: Long,
    val name: String,
    val email: String? = null,
)

sealed class Result<out T> {
    data class Ok<T>(val value: T) : Result<T>()
    data class Err(val message: String) : Result<Nothing>()
    object Loading : Result<Nothing>()
}

interface UserSource {
    suspend fun fetch(id: Long): User?

    fun all(): Flow<User>
}

/** Keeps users in memory and falls back to a remote source. */
class UserRepository(
    private val remote: UserSource,
    private val cache: MutableMap<Long, User> = mutableMapOf(),
) : UserSource {

    companion object {
        const val TAG = "UserRepository"

        fun empty(remote: UserSource): UserRepository {
            return UserRepository(remote)
        }
    }

    override suspend fun fetch(id: Long): User? {
        cache[id]?.let { return it }
        val user = remote.fetch(id) ?: return null
        cache[id] = user
        return user
    }

    override fun all(): Flow<User> = flow {
        for (user in cache.values) {
            emit(user)
        }
    }

    fun find(name: String): User? = cache.values.firstOrNull { it.name == name }

    @Throws(IllegalStateException::class)
    fun require(
        id: Long,
        message: String = "missing user {id}",
    ): User {
        return cache[id] ?: throw IllegalStateException(message)
    }

    inner class Editor(private val user: User) {
        fun rename(name: String): User {
            val copy = user.copy(name = name)
            cache[user.id] = copy
            return copy
        }
    }

    private fun <T : Comparable<T>> sorted(key: (User) -> T): List<User> =
        cache.values.sortedBy(key)
}

fun User.display(): String {
    return "$name <${email ?: "none"}>"
}

enum class Role(val level: Int) {
    ADMIN(3),
    EDITOR(2),
    VIEWER(1);

    fun canEdit(): Boolean = level >= 2
}

object Registry {
    private val roles = mutableMapOf<Long, Role>()

    fun grant(id: Long, role: Role) {
        roles[id] = role
    }
}

typealias UserMap = Map<Long, User>
