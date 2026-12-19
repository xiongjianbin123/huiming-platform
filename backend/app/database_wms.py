from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

SQLALCHEMY_DATABASE_WMS_URL = "sqlite:///./data/wms.db"

wms_engine = create_engine(
    SQLALCHEMY_DATABASE_WMS_URL,
    connect_args={"check_same_thread": False}
)
WmsSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=wms_engine)


class WmsBase(DeclarativeBase):
    pass


def get_wms_db():
    db = WmsSessionLocal()
    try:
        yield db
    finally:
        db.close()
