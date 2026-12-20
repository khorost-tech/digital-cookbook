import { PrismaPg } from "@prisma/adapter-pg";
import { PrismaClient } from "./generated/prisma/client.js";

export const APP = "node-prisma";
const url = new URL(process.env.DATABASE_URL!);
url.searchParams.set("application_name", APP);
export const prisma = new PrismaClient({ adapter: new PrismaPg({ connectionString: url.toString() }) });
export const mark = (edge: string, scenario: string) => prisma.$queryRawUnsafe(`SELECT 'da-mark ${edge} ${APP} ${scenario}'`);
