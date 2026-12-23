module Shop
  class Cart
    # Adds an item.
    def add(item, qty = 1)
      items << item
      if qty > 1
        puts "many"
      end
    end

    def self.empty
      new
    end
  end
end
