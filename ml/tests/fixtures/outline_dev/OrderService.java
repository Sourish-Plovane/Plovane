package com.example.shop;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;

/**
 * Places and looks up orders.
 */
@Service
public class OrderService implements AutoCloseable {

    private static final String PREFIX = "order-{";
    private final Map<String, Order> orders;

    /** Status an order moves through. */
    public enum Status {
        NEW, PAID, SHIPPED;

        public boolean isFinal() {
            return this == SHIPPED;
        }
    }

    /** One order line. */
    public static final class Line {
        final String sku;
        final int quantity;

        Line(String sku, int quantity) {
            this.sku = sku;
            this.quantity = quantity;
        }
    }

    public record Order(String id, List<Line> lines, Status status) {
        public Order {
            if (id == null) {
                throw new IllegalArgumentException("id");
            }
        }
    }

    public interface Listener {
        void placed(Order order);

        default void cancelled(Order order) {
            System.out.println("cancelled " + order.id());
        }
    }

    public OrderService(Map<String, Order> orders) {
        this.orders = orders;
    }

    @Override
    public void close() {
        orders.clear();
    }

    @Transactional(readOnly = false)
    public Order place(String id, List<Line> lines) {
        Order order = new Order(PREFIX + id, lines, Status.NEW);
        orders.put(order.id(), order);
        return order;
    }

    public Order place(String id, Line line) {
        List<Line> lines = new ArrayList<>();
        lines.add(line);
        return place(id, lines);
    }

    public Optional<Order> find(String id) {
        return Optional.ofNullable(orders.get(id));
    }

    public <T> List<T> mapAll(
            Function<Order, T> mapper,
            boolean paidOnly) throws IllegalStateException {
        List<T> out = new ArrayList<>();
        for (Order o : orders.values()) {
            if (!paidOnly || o.status() == Status.PAID) {
                out.add(mapper.apply(o));
            }
        }
        return out;
    }

    private static int count(List<Line> lines) {
        int total = 0;
        for (Line l : lines) total += l.quantity;
        return total;
    }

    synchronized void reset() {
        orders.clear();
    }

    public abstract static class Report {
        abstract String render();

        protected String title() {
            return "Report }";
        }
    }
}
