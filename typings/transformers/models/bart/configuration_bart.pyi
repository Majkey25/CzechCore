class BartConfig:
    def __init__(
        self,
        *,
        vocab_size: int = ...,
        d_model: int = ...,
        encoder_layers: int = ...,
        decoder_layers: int = ...,
        encoder_attention_heads: int = ...,
        decoder_attention_heads: int = ...,
        encoder_ffn_dim: int = ...,
        decoder_ffn_dim: int = ...,
        max_position_embeddings: int = ...,
        decoder_start_token_id: int = ...,
        bos_token_id: int = ...,
        pad_token_id: int = ...,
        eos_token_id: int = ...,
    ) -> None: ...
