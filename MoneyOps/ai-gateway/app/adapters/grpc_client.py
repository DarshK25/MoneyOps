"""
gRPC Client for MoneyOps.
Replaces HTTP calls in backend_adapter.py with low-latency gRPC.
"""
from typing import Optional, Any, Dict, List
import grpc
import asyncio

# Import generated gRPC stubs
from app.grpc.gen import moneyops_pb2, moneyops_pb2_grpc
from app.grpc.gen.moneyops_pb2 import (  # noqa: F401
    GetInvoicesRequest,
    GetInvoiceRequest,
    CreateInvoiceRequest,
    MarkPaidRequest,
    InvoiceItem as GrpcInvoiceItem,
    InvoiceStatus,
    GetClientsRequest,
    CreateClientRequest,
    FinanceMetricsRequest,
    FinancialSummaryRequest,
    Empty,
)
from app.config import settings


def _org_context_interceptor():
    """Injects x-org-id / x-user-id metadata onto every outgoing call.

    The backend's OrgContextServerInterceptor reads these to populate its
    OrgContext ThreadLocal (tenant attribution for audit logging etc.).
    The org id is taken from the request payload when the proto message
    carries one, otherwise from the current request's org contextvar.
    """
    from app.utils.tracing import get_org_id

    def _with_org_metadata(details, request):
        org_id = getattr(request, "org_id", "") or get_org_id() or ""
        return details._replace(
            metadata=list(details.metadata or []) + [("x-org-id", str(org_id))]
        )

    async def _first_of(iterator):
        async for item in iterator:
            return item
        return None

    class _PrefixedIterator:
        """Replays the peeked first request, then the rest of the stream."""
        def __init__(self, first, rest):
            self._first = first
            self._rest = rest

        def __aiter__(self):
            return self

        async def __anext__(self):
            if self._first is not None:
                item, self._first = self._first, None
                return item
            return await self._rest.__anext__()

    class _Interceptor(grpc.aio.UnaryUnaryClientInterceptor,
                       grpc.aio.UnaryStreamClientInterceptor,
                       grpc.aio.StreamUnaryClientInterceptor,
                       grpc.aio.StreamStreamClientInterceptor):
        async def intercept_unary_unary(self, continuation, client_call_details, request):
            return await continuation(
                _with_org_metadata(client_call_details, request), request)

        async def intercept_unary_stream(self, continuation, client_call_details, request):
            return await continuation(
                _with_org_metadata(client_call_details, request), request)

        async def intercept_stream_unary(self, continuation, client_call_details, request_iterator):
            first = await _first_of(request_iterator)
            if first is None:
                return await continuation(client_call_details, request_iterator)
            details = _with_org_metadata(client_call_details, first)
            return await continuation(details, _PrefixedIterator(first, request_iterator))

        async def intercept_stream_stream(self, continuation, client_call_details, request_iterator):
            first = await _first_of(request_iterator)
            if first is None:
                return await continuation(client_call_details, request_iterator)
            details = _with_org_metadata(client_call_details, first)
            return await continuation(details, _PrefixedIterator(first, request_iterator))

    return _Interceptor()


class GRPCClient:
    """
    gRPC client for communicating with Core Backend.
    Uses protocol buffers for efficient serialization.
    """

    def __init__(self, host: str = None, port: int = None):
        self.host = host or settings.GRPC_CLIENT_HOST
        self.port = port or settings.GRPC_CLIENT_PORT
        self.channel = None
        self._connect()

    def _connect(self):
        """Create gRPC channel with connection pooling"""
        target = f"{self.host}:{self.port}"
        self.channel = grpc.aio.insecure_channel(
            target,
            options=[
                ('grpc.max_send_message_length', 50 * 1024 * 1024),  # 50MB
                ('grpc.max_receive_message_length', 50 * 1024 * 1024),
                ('grpc.keepalive_time_ms', 30000),
                ('grpc.keepalive_timeout_ms', 10000),
            ],
            interceptors=[_org_context_interceptor()],
        )

    async def get_invoices(
        self,
        org_id: str,
        status: Optional[str] = None
    ) -> Dict[str, Any]:
        """Get invoices via gRPC."""
        try:
            stub = moneyops_pb2_grpc.InvoiceServiceStub(self.channel)

            # Map status string to enum
            status_enum = InvoiceStatus.INVOICE_STATUS_UNSPECIFIED
            if status:
                status_map = {
                    "DRAFT": InvoiceStatus.DRAFT,
                    "SENT": InvoiceStatus.SENT,
                    "OVERDUE": InvoiceStatus.OVERDUE,
                    "PAID": InvoiceStatus.PAID,
                    "CANCELLED": InvoiceStatus.CANCELLED,
                }
                status_enum = status_map.get(status.upper(), InvoiceStatus.INVOICE_STATUS_UNSPECIFIED)

            request = GetInvoicesRequest(
                org_id=org_id,
                status=status_enum,
                limit=100,
            )
            response = await stub.GetInvoices(request, timeout=30)

            if response.success:
                invoices = []
                for inv in response.invoices:
                    invoices.append({
                        "id": inv.id,
                        "invoiceNumber": inv.invoice_number,
                        "clientId": inv.client_id,
                        "orgId": inv.org_id,
                        "totalAmount": inv.total_amount,
                        "status": inv.status,
                        "dueDate": inv.due_date,
                        "createdAt": inv.created_at,
                        "description": inv.description,
                    })
                return {
                    "success": True,
                    "data": invoices,
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def get_invoice(
        self,
        invoice_id: str,
        org_id: str
    ) -> Dict[str, Any]:
        """Get a single invoice via gRPC."""
        try:
            stub = moneyops_pb2_grpc.InvoiceServiceStub(self.channel)
            request = GetInvoiceRequest(
                invoice_id=invoice_id,
                org_id=org_id,
            )
            response = await stub.GetInvoice(request, timeout=30)

            if response.success:
                inv = response.invoice
                return {
                    "success": True,
                    "data": {
                        "id": inv.id,
                        "invoiceNumber": inv.invoice_number,
                        "clientId": inv.client_id,
                        "orgId": inv.org_id,
                        "totalAmount": inv.total_amount,
                        "status": inv.status,
                        "dueDate": inv.due_date,
                        "createdAt": inv.created_at,
                        "description": inv.description,
                    },
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def mark_invoice_paid(
        self,
        invoice_id: str,
        org_id: str,
        payment_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Mark invoice as paid via gRPC"""
        try:
            stub = moneyops_pb2_grpc.InvoiceServiceStub(self.channel)

            request = MarkPaidRequest(
                invoice_id=invoice_id,
                org_id=org_id,
                amount=payment_data.get("amount", 0),
                description=payment_data.get("description", ""),
                payment_date=payment_data.get("paymentDate", ""),
            )
            response = await stub.MarkPaid(request, timeout=30)

            if response.success:
                inv = response.invoice
                return {
                    "success": True,
                    "data": {
                        "id": inv.id,
                        "status": inv.status,
                        "invoiceNumber": inv.invoice_number,
                    },
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def create_invoice(self, org_id: str, invoice_data: Dict[str, Any]) -> Dict[str, Any]:
        """Create invoice via gRPC"""
        try:
            stub = moneyops_pb2_grpc.InvoiceServiceStub(self.channel)

            # Convert items if present
            items = []
            if "items" in invoice_data:
                for item in invoice_data["items"]:
                    items.append(GrpcInvoiceItem(
                        description=item.get("description", ""),
                        quantity=item.get("quantity", 1),
                        unit_price=item.get("unitPrice", 0),
                        amount=item.get("amount", 0),
                    ))

            request = CreateInvoiceRequest(
                org_id=org_id,
                client_id=invoice_data.get("clientId", ""),
                total_amount=invoice_data.get("totalAmount", 0),
                due_date=invoice_data.get("dueDate", ""),
                description=invoice_data.get("description", ""),
                items=items,
            )
            response = await stub.CreateInvoice(request, timeout=30)

            if response.success:
                inv = response.invoice
                return {
                    "success": True,
                    "data": {
                        "id": inv.id,
                        "invoiceNumber": inv.invoice_number,
                        "status": inv.status,
                        "totalAmount": inv.total_amount,
                    },
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def get_clients(
        self,
        org_id: str,
        limit: int = 100
    ) -> Dict[str, Any]:
        """Get clients via gRPC."""
        try:
            stub = moneyops_pb2_grpc.ClientServiceStub(self.channel)
            request = GetClientsRequest(
                org_id=org_id,
                limit=limit,
            )
            response = await stub.GetClients(request, timeout=30)

            if response.success:
                clients = []
                for client in response.clients:
                    clients.append({
                        "id": client.id,
                        "name": client.display_name,
                        "email": client.email,
                        "status": client.status,
                        "orgId": client.org_id,
                    })
                return {
                    "success": True,
                    "data": clients,
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def create_client(
        self,
        org_id: str,
        client_data: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Create client via gRPC."""
        try:
            stub = moneyops_pb2_grpc.ClientServiceStub(self.channel)
            request = CreateClientRequest(
                org_id=org_id,
                name=client_data.get("name", ""),
                email=client_data.get("email", ""),
                phone=client_data.get("phone", ""),
                gst_number=client_data.get("gstin", ""),
            )
            response = await stub.CreateClient(request, timeout=30)

            if response.success:
                client = response.client
                return {
                    "success": True,
                    "data": {
                        "id": client.id,
                        "name": client.display_name,
                        "email": client.email,
                        "status": client.status,
                    },
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def get_finance_metrics(
        self,
        org_id: str,
        business_id: str = "1"
    ) -> Dict[str, Any]:
        """Get finance metrics via gRPC."""
        try:
            stub = moneyops_pb2_grpc.FinanceServiceStub(self.channel)
            request = FinanceMetricsRequest(
                org_id=org_id,
                business_id=business_id,
            )
            response = await stub.GetFinanceMetrics(request, timeout=30)

            if response.success and response.data:
                data = response.data
                return {
                    "success": True,
                    "data": {
                        "revenue": data.total_revenue,
                        "expenses": data.total_expenses,
                        "netProfit": data.net_profit,
                        "cashBalance": data.cash_balance,
                        "outstandingInvoices": data.outstanding_invoices,
                        "outstandingAmount": data.outstanding_amount,
                    },
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def get_financial_summary(
        self,
        org_id: str
    ) -> Dict[str, Any]:
        """Get financial summary via gRPC."""
        try:
            stub = moneyops_pb2_grpc.FinanceServiceStub(self.channel)
            request = FinancialSummaryRequest(
                org_id=org_id,
            )
            response = await stub.GetFinancialSummary(request, timeout=30)

            if response.success and response.data:
                data = response.data
                return {
                    "success": True,
                    "data": {
                        "totalIncome": data.total_income,
                        "totalExpense": data.total_expense,
                        "recentTransactions": [
                            {
                                "id": tx.id,
                                "type": tx.type,
                                "amount": tx.amount,
                                "description": tx.description,
                                "date": tx.date,
                                "category": tx.category,
                            }
                            for tx in data.recent_transactions
                        ],
                    },
                    "source": "grpc",
                }
            else:
                error_msg = response.error.message if response.error else "Unknown error"
                return {
                    "success": False,
                    "error": f"gRPC error: {error_msg}",
                    "source": "grpc",
                }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def send_collection_email(
        self,
        invoice_id: str,
        client_email: str,
        client_name: str,
        invoice_number: str,
        amount: float,
        due_date: str,
        org_id: Optional[str] = None,
        tone: str = "gentle",
    ) -> Dict[str, Any]:
        """Send collection email via gRPC"""
        try:
            stub = moneyops_pb2_grpc.NotificationServiceStub(self.channel)

            request = moneyops_pb2.SendCollectionEmailRequest(
                invoice_id=invoice_id,
                client_email=client_email,
                client_name=client_name,
                invoice_number=invoice_number,
                amount=amount,
                due_date=due_date,
                org_id=org_id or "",
                tone=tone,
            )
            response = await stub.SendCollectionEmail(request, timeout=30)

            return {
                "success": response.success,
                "sent": response.sent,
                "recipient": response.recipient,
                "error": response.error.message if response.error else None,
                "source": "grpc",
            }
        except grpc.RpcError as e:
            return {
                "success": False,
                "error": f"gRPC error: {e.code()}: {e.details()}",
                "source": "grpc",
            }
        except Exception as e:
            return {
                "success": False,
                "error": str(e),
                "source": "grpc",
            }

    async def close(self):
        """Close gRPC channel"""
        if self.channel:
            await self.channel.close()


# Singleton instance
grpc_client = GRPCClient()
