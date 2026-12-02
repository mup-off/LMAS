import uuid

from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from accounts.models import User

from .models import AdjustmentRequest, Lot, StockMovement
from .services import record_movement, request_adjustment

Role = User.Role
T = StockMovement.Type

# Which roles may record each movement type directly (Admin may record any).
# Storekeepers change stock counts through adjustment requests (AdjustmentRequest), not ADJUST.
MOVEMENT_ROLES = {
    T.RECEIVE: (Role.STOREKEEPER,),
    T.PUTAWAY: (Role.STOREKEEPER,),
    T.TRANSFER: (Role.STOREKEEPER,),
    T.PICK: (Role.STOREKEEPER,),
    T.DISPATCH: (Role.DISPATCHER,),
    T.ADJUST: (),
}


class LotSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    qr_payload = serializers.CharField(read_only=True)

    class Meta:
        model = Lot
        fields = ["id", "product", "product_sku", "lot_number", "supplier", "manufactured_date",
                  "expiry_date", "condition", "condition_note", "condition_updated_at", "qr_payload", "created_at"]
        read_only_fields = ["condition", "condition_note", "condition_updated_at"]
        extra_kwargs = {"lot_number": {"required": False}}

    def create(self, validated_data):
        if not validated_data.get("lot_number"):
            # Temporary unique value, replaced by L-<id> once the row exists.
            validated_data["lot_number"] = f"TMP-{uuid.uuid4().hex[:12]}"
            lot = super().create(validated_data)
            lot.lot_number = f"L-{lot.pk:06d}"
            lot.save(update_fields=["lot_number"])
            return lot
        return super().create(validated_data)


class StockMovementSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    # Method fields: a "source='from_location.__str__'" field would call str() on None and return
    # "<method-wrapper '__str__' of NoneType ...>" for movements that have no from/to location.
    from_location_code = serializers.SerializerMethodField()
    to_location_code = serializers.SerializerMethodField()
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = StockMovement
        fields = ["id", "movement_type", "product", "product_sku", "lot", "lot_number",
                  "from_location", "from_location_code", "to_location", "to_location_code",
                  "quantity", "reference", "reason_code", "note", "username", "created_at"]
        read_only_fields = ["created_at"]

    def get_from_location_code(self, m):
        return str(m.from_location) if m.from_location_id else None

    def get_to_location_code(self, m):
        return str(m.to_location) if m.to_location_id else None

    def validate(self, attrs):
        user = self.context["request"].user
        allowed = MOVEMENT_ROLES[attrs["movement_type"]]
        if not user.has_role(*allowed):
            hint = " Use an adjustment request instead." if attrs["movement_type"] == T.ADJUST else ""
            raise serializers.ValidationError(
                f"Your role ({user.get_role_display()}) cannot record {attrs['movement_type']} movements.{hint}"
            )
        return attrs

    def create(self, validated_data):
        try:
            return record_movement(user=self.context["request"].user, **validated_data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict if hasattr(exc, "error_dict") else exc.messages
            )


class StockBalanceSerializer(serializers.Serializer):
    product = serializers.IntegerField()
    product_sku = serializers.CharField()
    product_name = serializers.CharField()
    lot = serializers.IntegerField(allow_null=True)
    lot_number = serializers.CharField(allow_null=True)
    expiry_date = serializers.DateField(allow_null=True)
    lot_condition = serializers.CharField(allow_null=True)
    location = serializers.IntegerField(allow_null=True)
    location_code = serializers.CharField(allow_null=True)
    warehouse_code = serializers.CharField(allow_null=True)
    quantity = serializers.IntegerField()


class AdjustmentRequestSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    lot_number = serializers.CharField(source="lot.lot_number", read_only=True, default=None)
    location_code = serializers.CharField(source="location.__str__", read_only=True)
    requested_by_username = serializers.CharField(source="requested_by.username", read_only=True)
    reviewed_by_username = serializers.CharField(source="reviewed_by.username", read_only=True, default=None)

    class Meta:
        model = AdjustmentRequest
        fields = ["id", "product", "product_sku", "lot", "lot_number", "location", "location_code", "direction",
                  "quantity", "reason_code", "note", "status", "auto_approved", "requested_by_username",
                  "requested_at", "reviewed_by_username", "reviewed_at", "review_note", "movement"]
        read_only_fields = ["status", "auto_approved", "requested_at", "reviewed_at", "review_note", "movement"]

    def create(self, validated_data):
        try:
            return request_adjustment(user=self.context["request"].user, **validated_data)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(
                exc.message_dict if hasattr(exc, "error_dict") else exc.messages
            )


class ReviewSerializer(serializers.Serializer):
    note = serializers.CharField(required=False, allow_blank=True, default="")


class ConditionSerializer(serializers.Serializer):
    condition = serializers.ChoiceField(choices=Lot.Condition.choices)
    note = serializers.CharField(required=False, allow_blank=True, default="")
