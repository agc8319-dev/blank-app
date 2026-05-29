// Centralized Jobber GraphQL documents.
//
// Schema-path notes (see README "Step 0" for the full verification summary):
//   CONFIRMED via public docs / GraphiQL schema:
//     - invoices(...) connection; Invoice.invoiceStatus : InvoiceStatusTypeEnum!
//     - Invoice.amounts : InvoiceAmounts (subtotal = pre-tax)
//     - Visit.timeSheetEntries : TimeSheetEntryConnection
//     - TimeSheetEntry.finalDuration (Seconds, 0 while ticking), .ticking,
//       .approved, .user, .visit
//   ASSUMED — confirm in your account's GraphiQL before go-live (each is
//   isolated here so it is a one-line change if the path differs):
//     - Invoice -> Job(s) -> Visit(s) traversal (Invoice.jobs / Job.visits)
//     - Visit.assignedUsers
//     - The tag field shape on Visit/Job (tags as labeled nodes)
//
// All operations are QUERIES. There are intentionally no mutations in this file.

// Pull a page of invoices, newest-updated first, with everything needed to
// attribute revenue. We sort by UPDATED_AT so the caller can early-stop once it
// pages past the run window.
export const PAID_INVOICES_QUERY = /* GraphQL */ `
  query PaidInvoices($first: Int!, $after: String) {
    invoices(first: $first, after: $after, sort: { key: UPDATED_AT, direction: DESCENDING }) {
      pageInfo {
        hasNextPage
        endCursor
      }
      nodes {
        id
        invoiceNumber
        invoiceStatus
        updatedAt
        amounts {
          subtotal
          total
          taxAmount
          discountAmount
        }
        # ASSUMPTION: Invoice exposes its source jobs; confirm path in GraphiQL.
        jobs {
          nodes {
            id
            visits {
              nodes {
                id
                title
                # ASSUMPTION: Visit.assignedUsers. Trainer/Trainee tags are read
                # per-user so we can tell WHICH member is the trainer. If your
                # account tags at the visit level instead, the visit.tags block
                # below is the fallback signal.
                assignedUsers {
                  nodes {
                    id
                    name {
                      full
                    }
                    tags {
                      nodes {
                        label
                      }
                    }
                  }
                }
                # ASSUMPTION: tags shape — adjust accessor in invoices.js if different.
                tags {
                  nodes {
                    label
                  }
                }
                # CONFIRMED: visit-linked timesheet entries isolate on-site time.
                timeSheetEntries {
                  nodes {
                    id
                    finalDuration
                    approved
                    ticking
                    user {
                      id
                      name {
                        full
                      }
                    }
                  }
                }
              }
            }
          }
        }
      }
    }
  }
`;

// Lightweight introspection used by the Step 0 verifier (scripts/verifySchema.js).
export const TYPE_FIELDS_QUERY = /* GraphQL */ `
  query TypeFields($name: String!) {
    __type(name: $name) {
      name
      kind
      enumValues {
        name
      }
      fields {
        name
        type {
          name
          kind
          ofType {
            name
            kind
          }
        }
      }
    }
  }
`;
