import { relations } from 'drizzle-orm';
import {
  boolean,
  doublePrecision,
  integer,
  pgTable,
  serial,
  text,
  timestamp,
  uniqueIndex,
} from 'drizzle-orm/pg-core';

export const users = pgTable('users', {
  id: serial('id').primaryKey(),
  uid: text('uid').notNull().unique(),
  email: text('email').notNull(),
  displayName: text('display_name'),
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const expenses = pgTable('expenses', {
  id: serial('id').primaryKey(),
  userId: integer('user_id')
    .references(() => users.id, { onDelete: 'cascade' })
    .notNull(),
  txDate: text('tx_date').notNull(), // YYYY-MM-DD
  description: text('description').notNull(),
  category: text('category').notNull(),
  amount: doublePrecision('amount').notNull(), // Positive spend, negative refund (INR)
  isRefund: boolean('is_refund').default(false).notNull(),
  wasUncategorised: boolean('was_uncategorised').default(false).notNull(),
  source: text('source').default('manual').notNull(), // 'seed' | 'manual'
  createdAt: timestamp('created_at').defaultNow().notNull(),
});

export const monthlyBudgets = pgTable(
  'monthly_budgets',
  {
    id: serial('id').primaryKey(),
    userId: integer('user_id')
      .references(() => users.id, { onDelete: 'cascade' })
      .notNull(),
    category: text('category').notNull(),
    monthlyLimit: doublePrecision('monthly_limit').notNull(),
    updatedAt: timestamp('updated_at').defaultNow().notNull(),
  },
  (table) => [uniqueIndex('monthly_budgets_user_category_idx').on(table.userId, table.category)]
);

export const usersRelations = relations(users, ({ many }) => ({
  expenses: many(expenses),
  monthlyBudgets: many(monthlyBudgets),
}));

export const expensesRelations = relations(expenses, ({ one }) => ({
  user: one(users, {
    fields: [expenses.userId],
    references: [users.id],
  }),
}));

export const monthlyBudgetsRelations = relations(monthlyBudgets, ({ one }) => ({
  user: one(users, {
    fields: [monthlyBudgets.userId],
    references: [users.id],
  }),
}));
