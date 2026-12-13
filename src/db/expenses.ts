import { and, desc, eq } from 'drizzle-orm';
import { db } from './index.ts';
import { expenses, monthlyBudgets } from './schema.ts';
import {
  DEFAULT_MONTHLY_BUDGETS,
  type ExpenseCategory,
  type ExpenseRecord,
  type MonthlyBudgetRecord,
  generateRawExpensesDataset,
  isValidCategory,
  runCleaningPipeline,
} from '../utils/expensePipeline.ts';

export async function getOrSeedUserLedger(userId: number): Promise<{
  expenses: ExpenseRecord[];
  budgets: MonthlyBudgetRecord[];
}> {
  try {
    const [existingExpenses, existingBudgets] = await Promise.all([
      db
        .select()
        .from(expenses)
        .where(eq(expenses.userId, userId))
        .orderBy(desc(expenses.txDate), desc(expenses.id)),
      db.select().from(monthlyBudgets).where(eq(monthlyBudgets.userId, userId)),
    ]);

    let finalBudgets = existingBudgets;
    if (finalBudgets.length === 0) {
      await db
        .insert(monthlyBudgets)
        .values(
          DEFAULT_MONTHLY_BUDGETS.map((b) => ({
            userId,
            category: b.category,
            monthlyLimit: b.monthlyLimit,
          }))
        )
        .onConflictDoNothing();
      finalBudgets = await db
        .select()
        .from(monthlyBudgets)
        .where(eq(monthlyBudgets.userId, userId));
    }

    let finalExpenses = existingExpenses;
    if (finalExpenses.length === 0) {
      const audit = runCleaningPipeline(generateRawExpensesDataset());
      const seedPayload = audit.cleanedRows.map((row) => ({
        userId,
        txDate: row.txDate,
        description: row.description,
        category: row.category,
        amount: row.amount,
        isRefund: row.isRefund,
        wasUncategorised: row.wasUncategorised,
        source: 'seed',
      }));
      // Batch insert cleanly in chunks of 100
      for (let i = 0; i < seedPayload.length; i += 100) {
        await db.insert(expenses).values(seedPayload.slice(i, i + 100));
      }
      finalExpenses = await db
        .select()
        .from(expenses)
        .where(eq(expenses.userId, userId))
        .orderBy(desc(expenses.txDate), desc(expenses.id));
    }

    return {
      expenses: finalExpenses.map((row) => ({
        id: row.id,
        txDate: row.txDate,
        description: row.description,
        category: isValidCategory(row.category) ? row.category : 'Shopping',
        amount: Number(row.amount),
        isRefund: Boolean(row.isRefund),
        wasUncategorised: Boolean(row.wasUncategorised),
        source: row.source === 'manual' ? 'manual' : 'seed',
      })),
      budgets: finalBudgets
        .filter((b) => isValidCategory(b.category))
        .map((b) => ({
          category: b.category as ExpenseCategory,
          monthlyLimit: Number(b.monthlyLimit),
        })),
    };
  } catch (error) {
    console.error('Database ledger query failed:', error);
    throw new Error('Failed to load ledger from database.', { cause: error });
  }
}

export async function insertUserExpense(
  userId: number,
  entry: {
    txDate: string;
    description: string;
    category: ExpenseCategory;
    amount: number;
    isRefund: boolean;
  }
): Promise<ExpenseRecord> {
  try {
    const [inserted] = await db
      .insert(expenses)
      .values({
        userId,
        txDate: entry.txDate,
        description: entry.description,
        category: entry.category,
        amount: entry.amount,
        isRefund: entry.isRefund,
        wasUncategorised: false,
        source: 'manual',
      })
      .returning();

    return {
      id: inserted.id,
      txDate: inserted.txDate,
      description: inserted.description,
      category: inserted.category as ExpenseCategory,
      amount: Number(inserted.amount),
      isRefund: Boolean(inserted.isRefund),
      wasUncategorised: Boolean(inserted.wasUncategorised),
      source: 'manual',
    };
  } catch (error) {
    console.error('Database expense insert failed:', error);
    throw new Error('Failed to save expense entry.', { cause: error });
  }
}

export async function deleteUserExpense(
  userId: number,
  expenseId: number
): Promise<boolean> {
  try {
    const deleted = await db
      .delete(expenses)
      .where(and(eq(expenses.id, expenseId), eq(expenses.userId, userId)))
      .returning({ id: expenses.id });
    return deleted.length > 0;
  } catch (error) {
    console.error('Database expense delete failed:', error);
    throw new Error('Failed to delete expense entry.', { cause: error });
  }
}

export async function upsertUserBudget(
  userId: number,
  category: ExpenseCategory,
  monthlyLimit: number
): Promise<MonthlyBudgetRecord> {
  try {
    const [saved] = await db
      .insert(monthlyBudgets)
      .values({
        userId,
        category,
        monthlyLimit,
        updatedAt: new Date(),
      })
      .onConflictDoUpdate({
        target: [monthlyBudgets.userId, monthlyBudgets.category],
        set: {
          monthlyLimit,
          updatedAt: new Date(),
        },
      })
      .returning();

    return {
      category: saved.category as ExpenseCategory,
      monthlyLimit: Number(saved.monthlyLimit),
    };
  } catch (error) {
    console.error('Database budget upsert failed:', error);
    throw new Error('Failed to update monthly budget.', { cause: error });
  }
}
