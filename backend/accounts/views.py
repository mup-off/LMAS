from rest_framework import generics, status, viewsets
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from system import audit
from system.audit import AuditedViewSetMixin

from .models import User
from .permissions import IsAdmin
from .serializers import MeSerializer, UserSerializer


class UserViewSet(AuditedViewSetMixin, viewsets.ModelViewSet):
    """User management (Admin only). DELETE deactivates the account instead of removing it."""

    queryset = User.objects.order_by("username")
    serializer_class = UserSerializer
    permission_classes = [IsAdmin]
    filterset_fields = ["role", "is_active"]
    search_fields = ["username", "first_name", "last_name", "email"]

    def perform_update(self, serializer):
        # An Admin cannot change their own role or deactivate themselves (they would lock themselves out).
        if serializer.instance == self.request.user:
            data = serializer.validated_data
            if "role" in data and data["role"] != serializer.instance.role:
                raise ValidationError({"role": "You cannot change your own role."})
            if data.get("is_active") is False:
                raise ValidationError({"is_active": "You cannot deactivate your own account."})
        super().perform_update(serializer)

    def destroy(self, request, *args, **kwargs):
        user = self.get_object()
        if user == request.user:
            return Response({"detail": "You cannot deactivate your own account."}, status=status.HTTP_400_BAD_REQUEST)
        if user.is_active:
            user.is_active = False
            user.save(update_fields=["is_active"])
            audit.log(request, audit.Action.DEACTIVATE, user)
        return Response(self.get_serializer(user).data)


class MeView(generics.RetrieveUpdateAPIView):
    """The logged-in user's own profile."""

    serializer_class = MeSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class LoginView(TokenObtainPairView):
    """JWT login that records successful logins in the audit log."""

    def post(self, request, *args, **kwargs):
        serializer = TokenObtainPairSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        audit.log(request, audit.Action.LOGIN, serializer.user, user=serializer.user)
        return Response(serializer.validated_data, status=status.HTTP_200_OK)
