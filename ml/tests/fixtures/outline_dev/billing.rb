# frozen_string_literal: true

require "json"

# Billing helpers for invoices.
module Billing
  TAX = 0.2

  class Error < StandardError; end

  # One invoice and its lines.
  class Invoice
    attr_reader :lines, :customer

    def initialize(customer, lines = [])
      @customer = customer
      @lines = lines
    end

    def total
      lines.sum { |line| line[:price] * line[:qty] }
    end

    def total_with_tax = total * (1 + TAX)

    def to_json(*args)
      {
        customer: customer,
        lines: lines,
        total: total,
      }.to_json(*args)
    end

    def self.parse(text)
      data = JSON.parse(text)
      new(data["customer"], data["lines"])
    rescue JSON::ParserError => e
      raise Error, "bad invoice: #{e.message}"
    end

    def paid?
      @paid == true
    end

    def pay!
      if total.zero?
        raise Error, "nothing to pay"
      end
      @paid = true
    end

    class << self
      def blank(customer)
        new(customer)
      end
    end

    private

    def round(value)
      value.round(2)
    end
  end

  module_function

  def format_money(cents)
    format("%.2f", cents / 100.0)
  end

  Struct.new("Line", :sku, :qty) do
    def label
      "#{sku} x#{qty}"
    end
  end
end

def top_level_helper(items)
  items.each do |item|
    puts item
  end
end
