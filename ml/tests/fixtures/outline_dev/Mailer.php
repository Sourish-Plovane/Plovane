<?php

declare(strict_types=1);

namespace App\Mail;

use App\Models\User;

/**
 * Something that can send a message.
 */
interface Transport
{
    public function send(Message $message): bool;
}

trait Logs
{
    protected array $log = [];

    protected function log(string $line): void
    {
        $this->log[] = "[mail] {$line}";
    }
}

enum Priority: int
{
    case Low = 1;
    case High = 2;

    public function label(): string
    {
        return match ($this) {
            Priority::Low => 'low',
            Priority::High => 'high {',
        };
    }
}

final class Message
{
    public function __construct(
        public readonly string $to,
        public readonly string $subject,
        public readonly string $body = '',
        public Priority $priority = Priority::Low,
    ) {
    }
}

/**
 * Sends mail through a transport.
 */
abstract class Mailer
{
    use Logs;

    public function __construct(private Transport $transport)
    {
    }

    abstract protected function template(User $user): string;

    public function welcome(User $user): bool
    {
        $message = new Message($user->email, 'Welcome', $this->template($user));
        $this->log("welcome {$user->email}");
        return $this->transport->send($message);
    }

    public static function fake(): static
    {
        return new static(new class implements Transport {
            public function send(Message $message): bool
            {
                return true;
            }
        });
    }

    private function headers(
        array $extra = [],
        bool $html = false
    ): array {
        $headers = ['X-Mailer' => 'app'];
        if ($html) {
            $headers['Content-Type'] = 'text/html';
        }
        return array_merge($headers, $extra);
    }
}

function render_template(string $name, array $vars = []): string
{
    $text = file_get_contents(__DIR__ . "/templates/{$name}.txt");
    foreach ($vars as $key => $value) {
        $text = str_replace('{' . $key . '}', (string) $value, $text);
    }
    return $text;
}

$greet = function (string $name) use ($greeting): string {
    return "{$greeting}, {$name}";
};
