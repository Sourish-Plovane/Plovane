using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;

namespace Shop.Inventory
{
    /// <summary>An item on a shelf.</summary>
    public record Item(string Sku, int Count);

    public interface IStockSource
    {
        Task<int> CountAsync(string sku);
    }

    /// <summary>Tracks stock levels.</summary>
    public class Inventory : IStockSource
    {
        private readonly Dictionary<string, int> _stock = new();

        public event EventHandler<string> Changed;

        public int Total => _stock.Values.Sum();

        public string Name { get; set; } = "main {";

        public Inventory()
        {
        }

        public Inventory(IEnumerable<Item> items)
        {
            foreach (var item in items)
            {
                _stock[item.Sku] = item.Count;
            }
        }

        public Task<int> CountAsync(string sku)
        {
            return Task.FromResult(_stock.TryGetValue(sku, out var n) ? n : 0);
        }

        [Obsolete("Use Add(Item)")]
        public void Add(string sku, int count)
        {
            Add(new Item(sku, count));
        }

        public void Add(Item item)
        {
            _stock[item.Sku] = _stock.GetValueOrDefault(item.Sku) + item.Count;
            Changed?.Invoke(this, item.Sku);
        }

        public IEnumerable<T> Select<T>(
            Func<Item, T> map,
            int minimum = 0)
            where T : class
        {
            return _stock
                .Where(p => p.Value >= minimum)
                .Select(p => map(new Item(p.Key, p.Value)));
        }

        public static Inventory operator +(Inventory a, Item b)
        {
            a.Add(b);
            return a;
        }

        private bool Has(string sku) => _stock.ContainsKey(sku);

        internal sealed class Snapshot
        {
            public DateTime Taken { get; } = DateTime.UtcNow;

            public override string ToString()
            {
                return $"Snapshot {{{Taken:O}}}";
            }
        }

        public enum Level
        {
            Empty,
            Low,
            Full,
        }
    }

    public static class InventoryExtensions
    {
        public static bool IsEmpty(this Inventory inventory) => inventory.Total == 0;

        public static async Task<int> CountAllAsync(this IStockSource source, IEnumerable<string> skus)
        {
            var total = 0;
            foreach (var sku in skus)
            {
                total += await source.CountAsync(sku);
            }
            return total;
        }
    }

    public struct Range
    {
        public int Low;
        public int High;

        public bool Contains(int value) { return value >= Low && value <= High; }
    }
}
